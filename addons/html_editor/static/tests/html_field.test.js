import { HtmlField } from "@html_editor/fields/html_field";
import { FilePlugin } from "@html_editor/main/media/file_plugin";
import { MediaDialog } from "@html_editor/main/media/media_dialog/media_dialog";
import { stripHistoryIds } from "@html_editor/others/collaboration/collaboration_odoo_plugin";
import {
    getEditableDescendants,
    getEmbeddedProps,
} from "@html_editor/others/embedded_component_utils";
import { READONLY_MAIN_EMBEDDINGS } from "@html_editor/others/embedded_components/embedding_sets";
import { EmbeddedFilePlugin } from "@html_editor/others/embedded_components/plugins/embedded_file_plugin/embedded_file_plugin";
import { normalizeHTML, parseHTML } from "@html_editor/utils/html";
import { canRenderAsHTML } from "@html_editor/utils/sanitize";
import { Wysiwyg } from "@html_editor/wysiwyg";
import {
    advanceTime,
    after,
    animationFrame,
    beforeEach,
    click,
    describe,
    expect,
    hover,
    manuallyDispatchProgrammaticEvent,
    microTick,
    mockSendBeacon,
    press,
    queryAll,
    queryAllTexts,
    queryOne,
    test,
    tick,
    waitFor,
} from "@odoo/hoot";
import { onWillDestroy, proxy, signal, useProps, xml } from "@odoo/owl";
import {
    clickModalButton,
    clickSave,
    contains,
    defineModels,
    defineParams,
    destroyApp,
    fields,
    installLanguages,
    models,
    mountView,
    mountViewInDialog,
    onRpc,
    patchWithCleanup,
    serverState,
    toggleActionMenu,
    toggleMenuItem,
} from "@web/../tests/web_test_helpers";
import { assets } from "@web/core/assets";
import { location } from "@web/core/browser/browser";
import { delay } from "@web/core/utils/concurrency";
import { patch } from "@web/core/utils/patch";
import { FormController } from "@web/views/form/form_controller";
import { PLUGINS_TO_EXCLUDE } from "./_helpers/editor";
import { Counter, EmbeddedWrapperMixin } from "./_helpers/embedded_component";
import { unformat } from "./_helpers/format";
import { moveSelectionOutsideEditor, setSelection } from "./_helpers/selection";
import { expandToolbar } from "./_helpers/toolbar";
import { expectElementCount } from "./_helpers/ui_expectations";
import {
    ensureDistinctHistoryCommit,
    insertText,
    pasteHtml,
    pasteOdooEditorHtml,
    pasteText,
    undo,
} from "./_helpers/user_actions";

class Partner extends models.Model {
    txt = fields.Html({ trim: true });
    name = fields.Char();

    _records = [
        { id: 1, name: "first", txt: "<p>first</p>" },
        { id: 2, name: "second", txt: "<p>second</p>" },
    ];

    _onChanges = {
        name(record) {
            if (record.name) {
                record.txt = `<p>${record.name}</p>`;
            }
        },
    };
}

class IrAttachment extends models.Model {
    _name = "ir.attachment";
    name = fields.Char();
    description = fields.Char();
    mimetype = fields.Char();
    checksum = fields.Char();
    url = fields.Char();
    type = fields.Char();
    res_id = fields.Integer();
    res_model = fields.Char();
    public = fields.Boolean();
    access_token = fields.Char();
    image_src = fields.Char();
    image_width = fields.Integer();
    image_height = fields.Integer();
    original_id = fields.Many2one({ relation: "ir.attachment" });

    _records = [
        {
            id: 1,
            name: "image",
            description: "",
            mimetype: "image/png",
            checksum: false,
            url: "/web/image/123/transparent.png",
            type: "url",
            res_id: 0,
            res_model: false,
            public: true,
            access_token: false,
            image_src: "/web/image/123/transparent.png",
            image_width: 256,
            image_height: 256,
        },
        {
            id: 456,
            name: "gif image",
            description: "",
            mimetype: "image/gif",
            checksum: false,
            url: "/web/image/456/transparent.gif",
            type: "url",
            res_id: 0,
            res_model: false,
            public: true,
            access_token: false,
            image_src: "/web/image/456/transparent.gif",
            image_width: 256,
            image_height: 256,
        },
    ];
}

class User extends models.Model {
    _name = "res.users";
    has_group() {
        return true;
    }
}

defineModels([Partner, IrAttachment, User]);

let htmlEditor;
beforeEach(() => {
    patch(HtmlField.prototype, {
        onEditorLoad(editor) {
            htmlEditor = editor;
            return super.onEditorLoad(...arguments);
        },
        getConfig() {
            const config = super.getConfig();
            config.Plugins = config.Plugins.filter(
                (Plugin) => !["editorVersion", ...PLUGINS_TO_EXCLUDE].includes(Plugin.id)
            );
            return config;
        },
    });
});

function setSelectionInHtmlField(selector = "p", fieldName = "txt") {
    const anchorNode = queryOne(`[name='${fieldName}'] .odoo-editor-editable ${selector}`);
    setSelection({ anchorNode, anchorOffset: 0 });
    return anchorNode;
}

test("html field in readonly", async () => {
    await mountView({
        type: "form",
        resId: 1,
        resIds: [1, 2],
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html" readonly="1"/>
            </form>`,
    });
    expect(".odoo-editor-editable").toHaveCount(0);
    expect(`[name="txt"] .o_readonly`).toHaveCount(1);
    expect(`[name="txt"] .o_readonly`).toHaveInnerHTML("<p>first</p>");

    await contains(`.o_pager_next`).click();
    expect(".odoo-editor-editable").toHaveCount(0);
    expect(`[name="txt"] .o_readonly`).toHaveCount(1);
    expect(`[name="txt"] .o_readonly`).toHaveInnerHTML("<p>second</p>");

    await contains(`.o_pager_previous`).click();
    expect(".odoo-editor-editable").toHaveCount(0);
    expect(`[name="txt"] .o_readonly`).toHaveCount(1);
    expect(`[name="txt"] .o_readonly`).toHaveInnerHTML("<p>first</p>");
});

test("html field in readonly updated by onchange", async () => {
    await mountView({
        type: "form",
        resId: 1,
        resIds: [1, 2],
        resModel: "partner",
        arch: `
            <form>
                <field name="name"/>
                <field name="txt" widget="html" readonly="1"/>
            </form>`,
    });
    expect(".odoo-editor-editable").toHaveCount(0);
    expect(`[name="txt"] .o_readonly`).toHaveCount(1);
    expect(`[name="txt"] .o_readonly`).toHaveInnerHTML("<p>first</p>");

    await contains(`.o_field_widget[name=name] input`).edit("hello");
    expect(".odoo-editor-editable").toHaveCount(0);
    expect(`[name="txt"] .o_readonly`).toHaveCount(1);
    expect(`[name="txt"] .o_readonly`).toHaveInnerHTML("<p>hello</p>");
});

test("html field in readonly with embedded components", async () => {
    patch(Counter, {
        template: xml`
            <span t-ref="this.ref" class="counter" t-on-click="this.increment"><t t-out="this.name || ''"/>:<t t-out="this.value()"/></span>`,
    });
    patch(Counter.prototype, {
        setup() {
            super.setup();
            this.name = useProps.static("name");
            onWillDestroy(() => expect.step("destroyed"));
        },
    });
    // patchWithCleanup Array => cleanup keeps the last array entry set to undefined,
    // so it can not be used
    READONLY_MAIN_EMBEDDINGS.push({
        name: "counter",
        Component: Counter,
        getProps: (host) => ({
            ...getEmbeddedProps(host),
        }),
    });
    after(() => READONLY_MAIN_EMBEDDINGS.pop());
    Partner._records = [
        {
            id: 1,
            txt: `<div><span data-embedded="counter" data-embedded-props='{"name":"name"}'></span></div>`,
        },
    ];
    Partner._onChanges = {
        name(record) {
            record.txt = `<div><span data-embedded="counter"></span></div>`;
        },
    };
    await mountView({
        type: "form",
        resId: 1,
        resIds: [1],
        resModel: "partner",
        arch: `
            <form>
                <field name="name"/>
                <field name="txt" widget="html" readonly="1" options="{'embedded_components': True}"/>
            </form>`,
    });
    expect(".odoo-editor-editable").toHaveCount(0);
    expect(`[name="txt"] .o_readonly`).toHaveCount(1);
    expect(`[name="txt"] .o_readonly`).toHaveInnerHTML(
        `<div><span data-embedded="counter" data-embedded-props='{"name":"name"}'><span class="counter">name:0</span></div>`
    );
    click(".counter");
    await animationFrame();
    expect(`[name="txt"] .o_readonly`).toHaveInnerHTML(
        `<div><span data-embedded="counter" data-embedded-props='{"name":"name"}'><span class="counter">name:1</span></div>`
    );
    // trigger the onchange method for name, which will replace the txt value.
    await contains(`.o_field_widget[name=name] input`).edit("hello");
    await animationFrame();
    expect.verifySteps(["destroyed"]);
    expect(`[name="txt"] .o_readonly`).toHaveInnerHTML(
        `<div><span data-embedded="counter"><span class="counter">:0</span></div>`
    );

    destroyApp();
    expect.verifySteps(["destroyed"]);
});

test("html field in readonly with an embedded YouTube playlist", async () => {
    const list = "playlistId";
    Partner._records = [
        {
            id: 1,
            txt: `<div data-embedded="video" data-embedded-props='{"platform":"youtube","videoId":"","params":{"list":"${list}"}}'></div>`,
        },
    ];
    await mountView({
        type: "form",
        resId: 1,
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html" readonly="1" options="{'embedded_components': True}"/>
            </form>`,
    });
    expect(`[name="txt"] [data-embedded="video"] iframe`).toHaveAttribute(
        "data-src",
        `https://www.youtube.com/embed/videoseries?list=${list}`
    );
});

test("html field in readonly with embedded components and editable descendants", async () => {
    const Wrapper = EmbeddedWrapperMixin("editable");
    // patchWithCleanup Array => cleanup keeps the last array entry set to undefined,
    // so it can not be used
    READONLY_MAIN_EMBEDDINGS.push(
        {
            name: "wrapper",
            Component: Wrapper,
            getProps: (host) => ({ host }),
            getEditableDescendants,
        },
        {
            name: "counter",
            Component: Counter,
        }
    );
    after(() => {
        READONLY_MAIN_EMBEDDINGS.pop();
        READONLY_MAIN_EMBEDDINGS.pop();
    });
    Partner._records = [
        {
            id: 1,
            txt: `<div data-embedded="wrapper"><div data-embedded-editable="editable"><span data-embedded="counter"></span></div></div>`,
        },
    ];
    await mountView({
        type: "form",
        resId: 1,
        resIds: [1],
        resModel: "partner",
        arch: `
            <form>
                <field name="name"/>
                <field name="txt" widget="html" readonly="1" options="{'embedded_components': True}"/>
            </form>`,
    });
    expect(".odoo-editor-editable").toHaveCount(0);
    expect(`[name="txt"] .o_readonly`).toHaveCount(1);
    expect(`[name="txt"] .o_readonly`).toHaveInnerHTML(
        `<div data-embedded="wrapper"><div class="editable"><div data-embedded-editable="editable"><span data-embedded="counter"><span class="counter">Counter:0</span></span></div></div></div>`
    );
    click(".counter");
    await animationFrame();
    expect(`[name="txt"] .o_readonly`).toHaveInnerHTML(
        `<div data-embedded="wrapper"><div class="editable"><div data-embedded-editable="editable"><span data-embedded="counter"><span class="counter">Counter:1</span></span></div></div></div>`
    );
});

test("only external links should always open on a new tab in readonly", async () => {
    Partner._records = [
        {
            id: 1,
            txt: `
            <body>
                <p>first</p>
                <a class="internal" href="/contactus">Relative link</a>
                <a class="internal" href="${location.origin}/contactus">Internal link</a>
                <a class="external" href="https://google.com">External link</a>
            </body>`,
        },
        {
            id: 2,
            txt: `
            <body>
                <p>second</p>
                <a class="internal" href="/contactus2">Relative link</a>
                <a class="internal" href="${location.origin}/contactus2">Internal link</a>
                <a class="external" href="https://google2.com">External link</a>
            </body>`,
        },
    ];
    await mountView({
        type: "form",
        resId: 1,
        resIds: [1, 2],
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html" readonly="1"/>
            </form>`,
    });

    expect("[name='txt'] p").toHaveText("first");
    for (const link of queryAll("a.external")) {
        expect(link.getAttribute("target")).toBe("_blank");
        expect(link.getAttribute("rel")).toBe("noreferrer noopener");
    }
    for (const link of queryAll("a.internal")) {
        expect(link.getAttribute("target")).toBe(null);
        expect(link.getAttribute("rel")).toBe(null);
    }

    await contains(`.o_pager_next`).click();
    expect("[name='txt'] p").toHaveText("second");
    for (const link of queryAll("a.external")) {
        expect(link.getAttribute("target")).toBe("_blank");
        expect(link.getAttribute("rel")).toBe("noreferrer noopener");
    }
    for (const link of queryAll("a.internal")) {
        expect(link.getAttribute("target")).toBe(null);
        expect(link.getAttribute("rel")).toBe(null);
    }
});

test("XML-like self-closing elements are fixed in readonly mode", async () => {
    Partner._records = [
        {
            id: 1,
            txt: `<a href="#"/>outside<a href="#">inside</a>`,
        },
    ];
    await mountView({
        type: "form",
        resId: 1,
        resIds: [1, 2],
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html" readonly="1"/>
            </form>`,
    });
    expect(".odoo-editor-editable").toHaveCount(0);
    expect(`[name="txt"] .o_readonly`).toHaveCount(1);
    expect(`[name="txt"] .o_readonly`).toHaveInnerHTML(
        `<a href="#" target="_blank" rel="noreferrer noopener"></a>outside<a href="#" target="_blank" rel="noreferrer noopener">inside</a>`
    );
});

test("XML-like self-closing elements are fixed in editable mode", async () => {
    Partner._records = [
        {
            id: 1,
            txt: `<a href="#"/>outside<a href="#">inside</a>`,
        },
    ];
    await mountView({
        type: "form",
        resId: 1,
        resIds: [1, 2],
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html"/>
            </form>`,
    });
    expect(".odoo-editor-editable").toHaveCount(1);
    expect(`[name="txt"] .o_readonly`).toHaveCount(0);
    expect(`[name="txt"] .odoo-editor-editable`).toHaveInnerHTML(
        `<div class="o-paragraph">outside<a href="#">inside</a></div>`
    );
});

test("edit and save a html field", async () => {
    onRpc("web_save", ({ args }) => {
        expect(args[1]).toEqual({
            txt: "<p>testfirst</p>",
        });
        expect.step("web_save");
    });

    await mountView({
        type: "form",
        resId: 1,
        resIds: [1, 2],
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html"/>
            </form>`,
    });
    expect(".odoo-editor-editable p").toHaveText("first");
    expect(`.o_form_button_save`).not.toBeVisible();

    setSelectionInHtmlField();
    await insertText(htmlEditor, "test");
    await animationFrame();
    expect(".odoo-editor-editable p").toHaveText("testfirst");
    expect(".o_form_button_save").toBeVisible();

    await contains(".o_form_button_save").click();
    expect.verifySteps(["web_save"]);
    expect(".odoo-editor-editable p").toHaveText("testfirst");
    expect(`.o_form_button_save`).not.toBeVisible();
});

test("edit and save a html field containing JSON as some attribute values should keep the same wysiwyg", async () => {
    patch(Wysiwyg.prototype, {
        setup() {
            super.setup();
            expect.step("Setup Wysiwyg");
        },
    });
    onRpc("partner", "web_save", ({ args }) => {
        expect.step("web_save");
        // server representation does not have HTML entities
        args[1].txt = `<div data-value='{"myString":"myString"}'><p>content</p></div><p>first</p>`;
    });

    await mountView({
        type: "form",
        resId: 1,
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html"/>
            </form>`,
    });
    setSelectionInHtmlField();
    const value = JSON.stringify({
        myString: "myString",
    });
    pasteOdooEditorHtml(htmlEditor, `<div data-value=${value}><p>content</p></div>`);
    const txtField = queryOne('.o_field_html[name="txt"] .odoo-editor-editable');
    expect(txtField).toHaveInnerHTML(
        '<div class="o-paragraph" data-selection-placeholder=""><br></div>' +
            `<div data-value="{&quot;myString&quot;:&quot;myString&quot;}"><p>content</p></div><p>first</p>`
    );
    expect.verifySteps(["Setup Wysiwyg"]);

    await clickSave();
    expect.verifySteps(["web_save"]);
});

test("edit a html field in new form view dialog and close the dialog with 'escape'", async () => {
    await mountViewInDialog({
        type: "form",
        resModel: "partner",
        arch: `
            <form>
                <field name="name"></field>
                <field name="txt" widget="html"/>
            </form>`,
    });
    expect(".modal").toHaveCount(1);
    expect(".odoo-editor-editable div.o-paragraph").toHaveText("");

    await contains("[name='txt'] .odoo-editor-editable").focus();
    setSelectionInHtmlField("div.o-paragraph");
    await insertText(htmlEditor, "test");
    await animationFrame();
    expect(".odoo-editor-editable div.o-paragraph").toHaveText("test");
    expect(".o_form_button_save").toBeVisible();

    await press("escape");
    await animationFrame();
    expect(".modal").toHaveCount(0);
});

test("onchange update html field in edition", async () => {
    onRpc("web_save", ({ args }) => {
        expect(args[1]).toEqual({
            txt: "<p>testfirst</p>",
        });
        expect.step("web_save");
    });

    await mountView({
        type: "form",
        resId: 1,
        resIds: [1, 2],
        resModel: "partner",
        arch: `
            <form>
                <field name="name"/>
                <field name="txt" widget="html"/>
            </form>`,
    });
    expect(".odoo-editor-editable p").toHaveText("first");

    await contains(`.o_field_widget[name=name] input`).edit("hello");
    await animationFrame();
    expect(".odoo-editor-editable p").toHaveText("hello");
});

test("create new record and load it correctly", async () => {
    class Composer extends models.Model {
        linked_composer_id = fields.Many2one({ relation: "composer" });
        name = fields.Char();
        body = fields.Html({ trim: true });

        _records = [
            {
                id: 1,
                linked_composer_id: 2,
                name: "first",
                body: "<p>2</p>",
            },
            {
                id: 2,
                name: "second",
                linked_composer_id: 1,
                body: "<p></p>",
            },
        ];

        // Necessary for mobile
        _views = {
            kanban: `
                <kanban>
                    <templates>
                        <t t-name="card">
                            <field name="name"/>
                        </t>
                    </templates>
                </kanban>
            `,
        };

        _onChanges = {
            linked_composer_id(record) {
                record.body = `<p>${record.linked_composer_id}</p>`;
            },
        };
    }
    defineModels([Composer]);
    await mountView({
        type: "form",
        resId: 1,
        resModel: "composer",
        arch: `
            <form>
                <field name="body" widget="html"/>
                <field name="linked_composer_id"/>
            </form>`,
    });

    expect(".odoo-editor-editable").toHaveCount(1);
    expect(".odoo-editor-editable").toHaveInnerHTML("<p>2</p>");
    await contains(".o_input#linked_composer_id_0").click();
    await animationFrame();
    await contains(".ui-menu-item:contains(first), .o_kanban_record:contains(first)").click();
    await animationFrame();
    expect(".odoo-editor-editable").toHaveInnerHTML("<p>1</p>");
    await contains(".o_input#linked_composer_id_0").click();
    await animationFrame();
    await contains(".ui-menu-item:contains(second), .o_kanban_record:contains(second)").click();
    await animationFrame();
    expect(".odoo-editor-editable").toHaveInnerHTML("<p>2</p>");
});

test("edit a html field with `o-contenteditable-true` or `o-contenteditable-false` in its content should not reset the editable value when saving", async () => {
    patch(HtmlField.prototype, {
        updateValue() {
            expect.step("update_value");
            super.updateValue(...arguments);
        },
    });
    patch(Wysiwyg.prototype, {
        setup() {
            super.setup();
            // This should not be called again after the edit (if it is, it
            // means that the content was reset from the server value, and that
            // an entirely new editor replaced the previous one).
            expect.step("setup_wysiwyg");
        },
    });
    const getTxtValue = (innerContent, withContentEditable = false) =>
        `<div class="o-contenteditable-false"${
            withContentEditable ? ' contenteditable="false"' : ""
        }>outside<div class="o-contenteditable-true"${
            withContentEditable ? ' contenteditable="true"' : ""
        }><p>${innerContent}</p></div></div>`;
    Partner._records = [
        {
            id: 1,
            txt: getTxtValue("inside"),
        },
    ];
    onRpc("partner", "web_save", ({ args }) => {
        expect.step("web_save");
        // server representation removes `contenteditable` attribute
        let txt = args[1].txt;
        txt = txt.replace(` contenteditable="true"`, "");
        txt = txt.replace(` contenteditable="false"`, "");
        return [{ id: 1, txt }];
    });
    await mountView({
        type: "form",
        resId: 1,
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html"/>
            </form>`,
    });
    expect.verifySteps(["setup_wysiwyg"]);
    expect(`[name="txt"] .odoo-editor-editable`).toHaveInnerHTML(
        '<div class="o-paragraph" data-selection-placeholder=""><br></div>' +
            getTxtValue("inside", true) +
            '<div class="o-paragraph" data-selection-placeholder=""><br></div>'
    );
    setSelectionInHtmlField();
    pasteOdooEditorHtml(htmlEditor, "addon");
    expect(`[name="txt"] .odoo-editor-editable`).toHaveInnerHTML(
        '<div class="o-paragraph" data-selection-placeholder=""><br></div>' +
            getTxtValue("addoninside", true) +
            '<div class="o-paragraph" data-selection-placeholder=""><br></div>'
    );
    await clickSave();
    expect.verifySteps(["update_value", "update_value", "web_save"]);
});

test("blurring an inner contenteditable field by clicking outside should trigger update_value", async () => {
    patch(HtmlField.prototype, {
        updateValue() {
            expect.step("update_value");
            super.updateValue(...arguments);
        },
    });
    Partner._records = [
        {
            id: 1,
            txt: `<div contenteditable="false">outside<div contenteditable="true"><p class="inner">inside</p></div></div>`,
        },
    ];
    await mountView({
        type: "form",
        resId: 1,
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html"/>
            </form>`,
    });
    setSelection({ anchorNode: queryOne(".inner"), anchorOffset: 0 });
    await tick();
    await insertText(htmlEditor, "a");
    await click(document.body);
    expect.verifySteps(["update_value"]);
});

test.tags("focus required");
test("edit html field and blur multiple time should apply 1 onchange", async () => {
    const def = Promise.withResolvers();
    Partner._onChanges = {
        txt() {},
    };
    onRpc("partner", "onchange", async ({ args }) => {
        expect.step(`onchange: ${args[1].txt}`);
        await def.promise;
    });
    await mountView({
        type: "form",
        resId: 1,
        resIds: [1, 2],
        resModel: "partner",
        arch: `
            <form>
                <field name="name"/>
                <field name="txt" widget="html" options="{'codeview': true}"/>
            </form>`,
    });

    setSelectionInHtmlField();
    await insertText(htmlEditor, "Hello ");
    expect("[name='txt'] .odoo-editor-editable").toHaveInnerHTML("<p>Hello first </p>");

    await contains("[name='name'] input").click();
    expect.verifySteps(["onchange: <p>Hello first</p>"]);

    await contains("[name='txt'] .odoo-editor-editable").focus();
    await contains("[name='name'] input").click();
    def.resolve();
    await animationFrame();
    expect.verifySteps([]);
});

test.tags("focus required");
test("edit an html field during an onchange", async () => {
    const def = Promise.withResolvers();
    Partner._onChanges = {
        txt(record) {
            record.txt = "<p>New Value</p>";
        },
    };
    onRpc("partner", "onchange", async ({ args }) => {
        expect.step(`onchange: ${args[1].txt}`);
        await def.promise;
    });
    await mountView({
        type: "form",
        resId: 1,
        resIds: [1, 2],
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html" options="{'codeview': true}"/>
            </form>`,
    });

    setSelectionInHtmlField();
    await insertText(htmlEditor, "Hello ");
    expect("[name='txt'] .odoo-editor-editable").toHaveInnerHTML("<p>Hello first </p>");

    await contains(".o_form_view").click();
    expect.verifySteps(["onchange: <p>Hello first</p>"]);

    setSelectionInHtmlField();
    await insertText(htmlEditor, "Yop ");
    expect("[name='txt'] .odoo-editor-editable").toHaveInnerHTML("<p>Yop Hello first </p>");

    def.resolve();
    await animationFrame();
    expect("[name='txt'] .odoo-editor-editable").toHaveInnerHTML("<p>Yop Hello first </p>");
});

test("click on next/previous page", async () => {
    await mountView({
        type: "form",
        resId: 1,
        resIds: [1, 2],
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html"/>
            </form>`,
    });
    expect(".odoo-editor-editable p:contains(first)").toHaveCount(1);

    await contains(`.o_pager_next`).click();
    expect(".odoo-editor-editable p:contains(second)").toHaveCount(1);

    await contains(`.o_pager_previous`).click();
    expect(".odoo-editor-editable p:contains(first)").toHaveCount(1);
});

test("edit and switch page", async () => {
    onRpc("web_save", ({ args }) => {
        expect(args[1]).toEqual({
            txt: "<p>testfirst</p>",
        });
        expect.step("web_save");
    });
    await mountView({
        type: "form",
        resId: 1,
        resIds: [1, 2],
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html"/>
            </form>`,
    });
    expect(".odoo-editor-editable p").toHaveText("first");
    expect(`.o_form_button_save`).not.toBeVisible();

    setSelectionInHtmlField();
    await insertText(htmlEditor, "test");
    await animationFrame();
    expect(".odoo-editor-editable p").toHaveText("testfirst");
    expect(`.o_form_button_save`).toBeVisible();

    await contains(`.o_pager_next`).click();
    await animationFrame();
    expect(".odoo-editor-editable p").toHaveText("second");
    expect(`.o_form_button_save`).not.toBeVisible();
    expect.verifySteps(["web_save"]);

    await contains(`.o_pager_previous`).click();
    expect(".odoo-editor-editable p").toHaveText("testfirst");
    expect(`.o_form_button_save`).not.toBeVisible();
});

test("discard changes in html field in form", async () => {
    await mountView({
        type: "form",
        resId: 1,
        resIds: [1, 2],
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html"/>
            </form>`,
    });
    expect(".odoo-editor-editable p").toHaveText("first");
    expect(`.o_form_button_save`).not.toBeVisible();

    // move the hoot focus in the editor
    await click(".odoo-editor-editable");
    setSelectionInHtmlField();
    await insertText(htmlEditor, "test");
    await animationFrame();
    expect(".odoo-editor-editable p").toHaveText("testfirst");
    expect(`.o_form_button_cancel`).toBeVisible();

    await contains(`.o_form_button_cancel`).click();
    await animationFrame();
    expect(".odoo-editor-editable p").toHaveText("first");
    expect(`.o_form_button_cancel`).not.toBeVisible();
});

test("undo after discard html field changes in form", async () => {
    await mountView({
        type: "form",
        resId: 1,
        resIds: [1, 2],
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html"/>
            </form>`,
    });
    expect(".odoo-editor-editable p").toHaveText("first");
    expect(`.o_form_button_save`).not.toBeVisible();

    // move the hoot focus in the editor
    await click(".odoo-editor-editable");
    setSelectionInHtmlField();
    await insertText(htmlEditor, "tes");
    await ensureDistinctHistoryCommit();
    await insertText(htmlEditor, "t");
    await animationFrame();
    expect(".odoo-editor-editable p").toHaveText("testfirst");
    expect(`.o_form_button_cancel`).toBeVisible();

    await press(["ctrl", "z"]);
    expect(".odoo-editor-editable p").toHaveText("tesfirst");
    expect(`.o_form_button_cancel`).toBeVisible();

    await contains(`.o_form_button_cancel`).click();
    await animationFrame();
    expect(".odoo-editor-editable p").toHaveText("first");
    expect(`.o_form_button_cancel`).not.toBeVisible();

    await press(["ctrl", "z"]);
    expect(".odoo-editor-editable p").toHaveText("first");
    expect(`.o_form_button_cancel`).not.toBeVisible();
});

test("A new MediaDialog after switching record in a Form view should have the correct resId", async () => {
    patch(MediaDialog.prototype, {
        setup() {
            expect.step(`${this.props.resModel} : ${this.props.resId}`);
            this.size = "xl";
            this.contentClass = "o_select_media_dialog";
            this.title = "TEST";
            this.tabs = [];
            this.notebookPages = [];
            this.activeTab = signal("");
            this.isSaving = signal(false);
            this.selectedMedia = proxy({});
            // no call to super to avoid services dependencies
            // this test only cares about the props given to the dialog
        },
        onTabChange() {},
    });
    await mountView({
        type: "form",
        resId: 1,
        resIds: [1, 2],
        resModel: "partner",
        arch: `
                <form>
                    <field name="txt" widget="html"/>
                </form>`,
    });
    expect(".odoo-editor-editable p:contains(first)").toHaveCount(1);

    await contains(`.o_pager_next`).click();
    expect(".odoo-editor-editable p:contains(second)").toHaveCount(1);

    setSelectionInHtmlField();
    await insertText(htmlEditor, "/Media");
    await animationFrame();
    await expectElementCount(".o-we-powerbox", 1);
    expect(".active .o-we-command-name").toHaveText("Media");

    await press("Enter");
    await animationFrame();
    expect.verifySteps(["partner : 2"]);
});

test("Embed video by pasting video URL", async () => {
    Partner._records = [
        {
            id: 1,
            txt: "<p><br></p>",
        },
    ];
    const videoId = "qxb74CMR748";
    const videoURL = `https://www.youtube.com/watch?v=${videoId}`;
    await mountView({
        type: "form",
        resId: 1,
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html" options="{'debounceHints': false}"/>
            </form>`,
    });

    const anchorNode = setSelectionInHtmlField();

    // Paste a video URL.
    pasteText(htmlEditor, videoURL);
    await animationFrame();
    expect(anchorNode.outerHTML).toBe(`<p>${videoURL}</p>`);
    await expectElementCount(".o-we-powerbox", 1);
    expect(queryAllTexts(".o-we-command-name")).toEqual(["Embed YouTube Video", "Paste as URL"]);

    // Press Enter to select first option in the powerbox ("Embed Youtube Video").
    await press("Enter");
    // Insertion triggers `selectionchange` and `commit` creates a selection
    // placeholder. `fixSelectionInsideEditableRoot` moves the selection into it
    // and triggers another `selectionchange` that removes the selection
    // placeholder. So we must wait for the `.o-we-hint`.
    await waitFor(".o-we-hint");
    await animationFrame();
    const videoIframe = queryOne("div[data-embedded='video']");
    expect(videoIframe.nextElementSibling).toHaveOuterHTML(
        `<div class="o-paragraph o-we-hint" o-we-hint-text="Type &quot;/&quot; for commands"><br></div>`
    );
    expect(
        `div[data-embedded='video'] iframe[data-src="https://www.youtube.com/embed/${videoId}?enablejsapi=1&rel=0"]`
    ).toHaveCount(1);
});

test("Embedded video shouldn't have the 'media_iframe_video' class", async () => {
    const videoId = "nbso3NVz3p8";
    const videoURL = `https://www.youtube.com/watch?v=${videoId}`;

    await mountView({
        type: "form",
        resId: 1,
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html"/>
            </form>`,
    });

    setSelectionInHtmlField();

    // Open the video tab of the media dialog
    await insertText(htmlEditor, "/video");
    await waitFor(".o-we-powerbox");
    await press("Enter");
    await waitFor(".o_select_media_dialog");
    expect(".o_select_media_dialog .nav-link:contains('Videos')").toHaveClass("active");
    await animationFrame();

    await contains(".o_video_dialog_form textarea").edit(videoURL);
    await waitFor(".modal-dialog .modal-footer .btn-primary:not(:disabled)", { timeout: 2000 });
    await contains(".modal-dialog .modal-footer .btn-primary").click();
    await animationFrame();

    expect("div[data-embedded='video']").not.toHaveClass("media_iframe_video");
});

test("isDirty should be false when the content is being transformed by the editor", async () => {
    Partner._records = [
        {
            id: 1,
            txt: "<p><b>ab</b><b>c</b></p>",
        },
    ];
    await mountView({
        type: "form",
        resId: 1,
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html"/>
            </form>`,
    });

    expect(`[name='txt'] .odoo-editor-editable`).toHaveInnerHTML("<p><b>abc</b></p>", {
        message: "value should be sanitized by the editor",
    });
    expect(`.o_form_button_save`).not.toBeVisible();
});

test("isDirty should not be reset to false if onChange fired between getEditorContent and updateValue", async () => {
    let htmlField;
    const { promise: firstStep, resolve: resolveFirst } = Promise.withResolvers();
    const { promise: secondStep, resolve: resolveSecond } = Promise.withResolvers();
    const { promise: thirdStep, resolve: resolveThird } = Promise.withResolvers();
    patch(HtmlField.prototype, {
        setup() {
            super.setup();
            htmlField = this;
        },
        async getEditorContent() {
            const el = await super.getEditorContent();
            resolveFirst();
            await secondStep;
            return el;
        },
        async updateValue() {
            const updated = await super.updateValue(...arguments);
            resolveThird();
            return updated;
        },
    });
    await mountView({
        type: "form",
        resId: 1,
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html"/>
            </form>`,
    });
    expect(htmlField.isDirty).toBe(false);
    expect(`.o_form_button_save`).not.toBeVisible();
    const p = htmlField.editor.editable.querySelector("p");
    p.append(htmlField.editor.document.createTextNode("Second"));
    htmlField.editor.shared.history.commit();
    await clickSave();
    await firstStep;
    p.append(htmlField.editor.document.createTextNode("Third"));
    htmlField.editor.shared.history.commit();
    resolveSecond();
    await thirdStep;
    await animationFrame();
    expect(htmlField.editor.editable).toHaveInnerHTML(`<p>firstSecondThird</p>`);
    expect(htmlField.isDirty).toBe(true);
    expect(`.o_form_button_save`).toBeVisible();
});

test.tags("desktop");
test("link preview in Link Popover", async () => {
    Partner._records = [
        {
            id: 1,
            txt: "<p class='test_target'>abc<a href='http://test.test'>This website</a></p>",
        },
    ];
    await mountView({
        type: "form",
        resId: 1,
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html"/>
            </form>`,
    });

    expect(".test_target a").toHaveText("This website");

    // Open the popover option to edit the link
    setSelectionInHtmlField(".test_target a");
    await animationFrame();
    // Click on the edit link icon
    await contains("a.o_we_edit_link").click();
    expect(".o-we-linkpopover input.o_we_label_link").toHaveValue("This website", {
        message: "The label input field should match the link's content",
    });

    await contains(".o-we-linkpopover input.o_we_label_link").edit("Bad new label");
    expect(".o-we-linkpopover input.o_we_label_link").toHaveValue("Bad new label", {
        message: "The label input field should match the link's content",
    });
    // Click on Discard button to undo changes.
    await contains(".o-we-linkpopover .o_we_discard_link").click();
    await waitFor("a.o_we_edit_link");
    expect(".test_target a").toHaveText("This website");

    // Click on the edit link icon
    await contains("a.o_we_edit_link").click();
    expect(".o-we-linkpopover input.o_we_label_link").toHaveValue("This website", {
        message: "The label input field should match the link's content",
    });

    // Open the popover option to edit the link
    await contains(".o-we-linkpopover input.o_we_label_link").edit("New label");

    // Click "Save".
    await contains(".o-we-linkpopover .o_we_apply_link").click();
    expect(".test_target a").toHaveText("New label", {
        message: "The link's label should be updated",
    });

    // Click on the edit link icon
    await contains("a.o_we_edit_link").click();
    expect(".o-we-linkpopover input.o_we_label_link").toHaveValue("New label", {
        message: "The label input field should match the link's content",
    });

    // Open the popover option to edit the link
    await contains(".o-we-linkpopover input.o_we_label_link").edit("Final label");

    // Move selection outside for auto-save.
    setSelectionInHtmlField(".test_target");
    await expectElementCount(".o-we-linkpopover", 0);
    expect(".test_target a").toHaveText("Final label", {
        message: "The link's label should be updated",
    });
});

test("html field with a placeholder", async () => {
    Partner._records = [
        {
            id: 1,
            txt: false,
        },
    ];
    await mountView({
        type: "form",
        resId: 1,
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html" placeholder="test" options="{'debounceHints': false}"/>
            </form>`,
    });

    expect(`[name="txt"] .odoo-editor-editable`).toHaveInnerHTML(
        '<div class="o-paragraph o-we-hint" o-we-hint-text="test"><br></div>',
        { type: "html" }
    );

    setSelectionInHtmlField("div.o-paragraph");
    await tick();
    expect(`[name="txt"] .odoo-editor-editable`).toHaveInnerHTML(
        '<div class="o-paragraph o-we-hint" o-we-hint-text="Type &quot;/&quot; for commands"><br></div>',
        { type: "html" }
    );

    moveSelectionOutsideEditor();
    htmlEditor.editable.blur();
    await tick();
    expect(`[name="txt"] .odoo-editor-editable`).toHaveInnerHTML(
        '<div class="o-paragraph o-we-hint" o-we-hint-text="test"><br></div>',
        { type: "html" }
    );
});

test.tags("desktop");
test("should display overlay on video hover and handle video replacement and removal correctly", async () => {
    await mountView({
        type: "form",
        resId: 1,
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html"/>
            </form>`,
    });
    setSelectionInHtmlField();

    // Insert video
    await insertText(htmlEditor, "/video");
    await waitFor(".o-we-powerbox");
    expect(queryAllTexts(".o-we-command-name")[0]).toBe("Media");

    await press("Enter");
    await contains(".modal-body .nav-link:contains('Videos')").click();
    await waitFor("textarea[id='o_video_text']");

    const input = queryOne("textarea[id='o_video_text']");
    input.value = "https://www.youtube.com/embed/nbso3NVz3p8?rel=0&autoplay=0";
    manuallyDispatchProgrammaticEvent(input, "input", {
        inputType: "insertText",
    });
    await waitFor(".o_video_dialog_options", { timeout: 1500 });
    await click(queryOne(".modal-footer").firstChild);
    const embeddedVideoEl = await waitFor("div[data-embedded='video'] iframe");
    const iframeSrcBefore = embeddedVideoEl.dataset.src;

    // Hover on VideoBlock shows overlay
    await hover(queryOne("div[data-embedded='video']"));
    await expectElementCount(".video-overlay", 1);

    // Click on overlay and choose Replace
    await click(".video-overlay button");
    await waitFor(".o-dropdown-item");
    expect(queryAllTexts(".o-dropdown-item")[0]).toBe("Replace");
    await click(".o-dropdown-item [data-icon='swap_horiz']");
    await waitFor("textarea[id='o_video_text']");

    // Replace video
    const replaceInput = queryOne("textarea[id='o_video_text']");
    replaceInput.value = "https://www.youtube.com/embed/gbE3azm_Io0?rel=0&autoplay=0";
    manuallyDispatchProgrammaticEvent(replaceInput, "input", {
        inputType: "insertText",
    });
    await waitFor(
        '.o_video_dialog_iframe[data-src="https://www.youtube.com/embed/gbE3azm_Io0?enablejsapi=1&rel=0"]',
        { timeout: 1500 }
    );
    await click(queryOne(".modal-footer").firstChild);

    await waitFor(
        `div[data-embedded='video'] iframe[data-src="https://www.youtube.com/embed/gbE3azm_Io0?enablejsapi=1&rel=0"]`
    );
    const iframeSrcAfter = embeddedVideoEl.dataset.src;
    expect(iframeSrcBefore).not.toBe(iframeSrcAfter);

    // Hover VideoBlock again, and choose Remove
    await hover(queryOne("div[data-embedded='video']"));
    await expectElementCount(".video-overlay", 1);
    await click(".video-overlay button");
    await waitFor(".o-dropdown-item");
    expect(queryAllTexts(".o-dropdown-item")[1]).toBe("Remove");
    await click(".o-dropdown-item [data-icon='delete'].oi-filled");
    await expectElementCount('div[data-embedded="video"]', 0);
});

test.tags("mobile");
test("video options button available on mobile", async () => {
    await mountView({
        type: "form",
        resId: 1,
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html"/>
            </form>`,
    });
    setSelectionInHtmlField();

    // Insert video
    await insertText(htmlEditor, "/video");
    await waitFor(".o-we-powerbox");
    await click(".o-we-powerbox .o-we-command-name:contains('Media')");
    await contains(".modal-body .nav-link:contains('Videos')").click();
    await waitFor("textarea[id='o_video_text']");

    const input = queryOne("textarea[id='o_video_text']");
    input.value = "https://www.youtube.com/embed/nbso3NVz3p8?rel=0&autoplay=0";
    manuallyDispatchProgrammaticEvent(input, "input", {
        inputType: "insertText",
    });
    await waitFor(".o_video_dialog_options", { timeout: 1500 });
    await click(queryOne(".modal-footer").firstChild);
    await waitFor("div[data-embedded='video'] iframe");

    await expectElementCount("div[data-embedded='video'] .video-options-button", 1);

    await click("div[data-embedded='video'] .video-options-button");
    await waitFor(".o-dropdown-item");
    expect(queryAllTexts(".o-dropdown-item")).toEqual(["Replace", "Remove"]);
});

test("should preserve vertical video setting when reopening media dialog", async () => {
    const videoId = "nbso3NVz3p8";
    const videoURL = `https://www.youtube.com/watch?v=${videoId}`;

    await mountView({
        type: "form",
        resId: 1,
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html"/>
            </form>`,
    });
    setSelectionInHtmlField();

    // Open the video tab of the media dialog
    await insertText(htmlEditor, "/video");
    await waitFor(".o-we-powerbox");
    await press("Enter");
    await waitFor(".o_select_media_dialog");
    expect(".o_select_media_dialog .nav-link:contains('Videos')").toHaveClass("active");
    await animationFrame();

    await contains(".o_video_dialog_form textarea").edit(videoURL);

    // Wait for options to be rendered before interaction
    await waitFor(".o_video_dialog_form .o_video_dialog_options");
    await contains(
        ".o_video_dialog_form .o_video_dialog_options label:contains(Vertical) input"
    ).click();
    await advanceTime(200); // debounce

    // Confirm vertical class is applied in the preview area
    await waitFor(".modal-content .media_iframe_video .media_iframe_video_size_for_vertical");
    queryOne(".modal-content footer button:contains(Add)").click();
    await animationFrame();

    // In order to test the media dialog, we need to provide a real src for the iframe,
    // otherwise the media dialog won't recognize the existing video as valid.
    const iframeToFix = htmlEditor.editable.querySelector("iframe");
    iframeToFix.src = iframeToFix.dataset.src;

    // Hover on VideoBlock shows overlay
    await hover(queryOne("div[data-embedded='video']"));
    await expectElementCount(".video-options-button", 1);

    // Click on video options button and choose Replace
    await click(".video-options-button");
    await waitFor(".o-dropdown-item");
    expect(queryAllTexts(".o-dropdown-item")[0]).toBe("Replace");
    await click(".o-dropdown-item [data-icon='swap_horiz']");

    // Ensure the vertical setting is still active
    await waitFor(".o_video_dialog_form .o_video_dialog_options label:contains(Vertical) input");
    expect(
        ".o_video_dialog_form .o_video_dialog_options label:contains(Vertical) input"
    ).toBeChecked();
});

test("MediaDialog contains 'Videos' tab by default in html field", async () => {
    await mountView({
        type: "form",
        resId: 1,
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html"/>
            </form>`,
    });
    setSelectionInHtmlField();
    await insertText(htmlEditor, "/media");
    await waitFor(".o-we-powerbox");
    expect(queryAllTexts(".o-we-command-name")[0]).toBe("Media");

    await press("Enter");
    await animationFrame();
    expect(queryAllTexts(".o_select_media_dialog .nav-tabs .nav-item")).toEqual([
        "Images",
        "Documents",
        "Icons",
        "Videos",
    ]);
});

test("MediaDialog does not contain 'Videos' tab in html field when 'allowVideo' = false", async () => {
    await mountView({
        type: "form",
        resId: 1,
        resModel: "partner",
        arch: `
            <form>
            <field name="txt" widget="html" options="{'allowVideo': False}"/>
            </form>`,
    });

    setSelectionInHtmlField();
    await insertText(htmlEditor, "/media");
    await waitFor(".o-we-powerbox");
    expect(queryAllTexts(".o-we-command-name")[0]).toBe("Media");

    await press("Enter");
    await animationFrame();
    expect(queryAllTexts(".o_select_media_dialog .nav-tabs .nav-item")).toEqual([
        "Images",
        "Documents",
        "Icons",
    ]);
});

test("MediaDialog does not contain 'Videos' tab when sanitize = true and embedded_components = false", async () => {
    class SanitizePartner extends models.Model {
        _name = "sanitize.partner";

        txt = fields.Html({ sanitize: true });
        _records = [{ id: 1, txt: "<p>first sanitize</p>" }];
    }

    defineModels([SanitizePartner]);
    await mountView({
        type: "form",
        resId: 1,
        resModel: "sanitize.partner",
        arch: `
            <form>
                <field name="txt" widget="html" options="{'embedded_components': False}"/>
            </form>`,
    });
    setSelectionInHtmlField();
    await insertText(htmlEditor, "/media");
    await waitFor(".o-we-powerbox");
    expect(queryAllTexts(".o-we-command-name")[0]).toBe("Media");

    await press("Enter");
    await animationFrame();
    expect(queryAllTexts(".o_select_media_dialog .nav-tabs .nav-item")).toEqual([
        "Images",
        "Documents",
        "Icons",
    ]);
});

test("MediaDialog does not contain 'Videos' tab when sanitize = true and sanitize_tags = false", async () => {
    class SanitizePartner extends models.Model {
        _name = "sanitize.partner";

        txt = fields.Html({ sanitize: true, sanitize_tags: false });
        _records = [{ id: 1, txt: "<p>first sanitize</p>" }];
    }

    defineModels([SanitizePartner]);
    await mountView({
        type: "form",
        resId: 1,
        resModel: "sanitize.partner",
        arch: `
            <form>
                <field name="txt" widget="html" options="{'embedded_components': False}"/>
            </form>`,
    });
    setSelectionInHtmlField();
    await insertText(htmlEditor, "/media");
    await waitFor(".o-we-powerbox");
    expect(queryAllTexts(".o-we-command-name")[0]).toBe("Media");

    await press("Enter");
    await animationFrame();
    expect(queryAllTexts(".o_select_media_dialog .nav-tabs .nav-item")).toEqual([
        "Images",
        "Documents",
        "Icons",
    ]);
});

test("MediaDialog contains 'Videos' tab when sanitize_tags = true and 'allowVideo' = true", async () => {
    class SanitizePartner extends models.Model {
        _name = "sanitize.partner";

        txt = fields.Html({ sanitize_tags: true });
        _records = [{ id: 1, txt: "<p>first sanitize tags</p>" }];
    }

    defineModels([SanitizePartner]);
    await mountView({
        type: "form",
        resId: 1,
        resModel: "sanitize.partner",
        arch: `
            <form>
                <field name="txt" widget="html" options="{'allowVideo': True}"/>
            </form>`,
    });
    setSelectionInHtmlField();
    await insertText(htmlEditor, "/media");
    await waitFor(".o-we-powerbox");
    expect(queryAllTexts(".o-we-command-name")[0]).toBe("Media");

    await press("Enter");
    await animationFrame();
    expect(queryAllTexts(".o_select_media_dialog .nav-tabs .nav-item")).toEqual([
        "Images",
        "Documents",
        "Icons",
        "Videos",
    ]);
});

test("'Media' command is available by default", async () => {
    await mountView({
        type: "form",
        resId: 1,
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html"/>
            </form>`,
    });
    setSelectionInHtmlField();
    await insertText(htmlEditor, "/media");
    await waitFor(".o-we-powerbox");
    expect(queryAllTexts(".o-we-command-name")[0]).toBe("Media");
});

test("'Media' command is not available when 'allowImage' = false", async () => {
    await mountView({
        type: "form",
        resId: 1,
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html" options="{'allowImage': False}"/>
            </form>`,
    });
    setSelectionInHtmlField();
    await insertText(htmlEditor, "/media");
    await animationFrame();
    expect(queryAllTexts(".o-we-command-name")).not.toInclude("Media");
});

test("MediaDialog does not contain 'Documents' tab in html field when 'allowMediaDocuments' = false", async () => {
    await mountView({
        type: "form",
        resId: 1,
        resModel: "partner",
        arch: `
            <form>
            <field name="txt" widget="html" options="{'allowMediaDocuments': False}"/>
            </form>`,
    });

    setSelectionInHtmlField();
    await insertText(htmlEditor, "/media");
    await expectElementCount(".o-we-powerbox", 1);
    expect(queryAllTexts(".o-we-command-name")[0]).toBe("Media");

    await press("Enter");
    await expectElementCount(".o_select_media_dialog", 1);
    expect(queryAllTexts(".o_select_media_dialog .nav-tabs .nav-item")).toEqual([
        "Images",
        "Icons",
        "Videos",
    ]);
});

test("'Upload a file' command is not available when 'allowFile' = false", async () => {
    await mountView({
        type: "form",
        resId: 1,
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html" options="{'allowFile': False}"/>
            </form>`,
    });
    setSelectionInHtmlField();
    await insertText(htmlEditor, "/file");
    await animationFrame();
    expect(queryAllTexts(".o-we-command-name")).not.toInclude("Upload a file");
});

test.tags("desktop");
test("'Table wrapper' is not available when 'allowScrollableTables' = false", async () => {
    await mountView({
        type: "form",
        resId: 1,
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html" options="{'allowScrollableTables': False}"/>
            </form>`,
    });
    setSelectionInHtmlField();
    await insertText(htmlEditor, "/table");
    await expectElementCount(".o-we-powerbox", 1);
    await press("Enter");
    await expectElementCount(".o-we-tablepicker", 1);
    await press("Enter");
    await expectElementCount("table", 1);
    await expectElementCount(".o_table_wrapper", 0);
});

test.tags("mobile");
test("'Table wrapper' is not available when 'allowScrollableTables' = false (mobile)", async () => {
    await mountView({
        type: "form",
        resId: 1,
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html" options="{'allowScrollableTables': False}"/>
            </form>`,
    });
    setSelectionInHtmlField();
    await insertText(htmlEditor, "/table");
    await expectElementCount(".o-we-powerbox", 1);
    await press("Enter");
    await expectElementCount(".o-we-tablesizepopover", 1);
    await press("Enter");
    await expectElementCount("table", 1);
    await expectElementCount(".o_table_wrapper", 0);
});

test("codeview is not available by default", async () => {
    await mountView({
        type: "form",
        resId: 1,
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html"/>
            </form>`,
    });
    const node = queryOne(".odoo-editor-editable p");
    setSelection({ anchorNode: node, anchorOffset: 0, focusNode: node, focusOffset: 1 });
    await waitFor(".o-we-toolbar");
    expect(".o-we-toolbar button[name='codeview']").toHaveCount(0);
});

test("codeview is not available when not in debug mode", async () => {
    await mountView({
        type: "form",
        resId: 1,
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html" options="{'codeview': true}"/>
            </form>`,
    });
    const node = queryOne(".odoo-editor-editable p");
    setSelection({ anchorNode: node, anchorOffset: 0, focusNode: node, focusOffset: 1 });
    await waitFor(".o-we-toolbar");
    expect(".o-we-toolbar button[name='codeview']").toHaveCount(0);
});

test("codeview is available when option is active and in debug mode", async () => {
    serverState.debug = "1";
    await mountView({
        type: "form",
        resId: 1,
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html" options="{'codeview': true}"/>
            </form>`,
    });
    const node = queryOne(".odoo-editor-editable p");
    setSelection({ anchorNode: node, anchorOffset: 0, focusNode: node, focusOffset: 1 });
    await expandToolbar();
    expect(".o-we-toolbar button[name='codeview']").toHaveCount(1);
});

test("enable/disable codeview with editor toolbar", async () => {
    serverState.debug = "1";
    await mountView({
        type: "form",
        resId: 1,
        resIds: [1, 2],
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html" options="{'codeview': true}"/>
            </form>`,
    });
    expect("[name='txt'] .odoo-editor-editable").toHaveInnerHTML("<p> first </p>");
    expect("[name='txt'] textarea").toHaveCount(0);

    // Switch to code view
    const node = queryOne(".odoo-editor-editable p");
    setSelection({ anchorNode: node, anchorOffset: 0, focusNode: node, focusOffset: 1 });
    await expandToolbar();
    await contains(".o-we-toolbar button[name='codeview']").click();
    expect("[name='txt'] .odoo-editor-editable").toHaveClass("d-none");
    expect("[name='txt'] textarea").toHaveValue("<p>first</p>");

    // Switch to editor
    await contains(".o_codeview_btn").click();
    expect("[name='txt'] .odoo-editor-editable").toHaveInnerHTML("<p> first </p>");
    expect("[name='txt'] textarea").toHaveCount(0);
});

test("edit and enable/disable codeview with editor toolbar", async () => {
    serverState.debug = "1";
    onRpc("partner", "web_save", ({ args }) => {
        expect(args[1].txt).toBe("<div></div>");
        expect.step("web_save");
    });
    await mountView({
        type: "form",
        resId: 1,
        resIds: [1, 2],
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html" options="{'codeview': true}"/>
            </form>`,
    });

    setSelectionInHtmlField();
    await insertText(htmlEditor, "Hello");
    await ensureDistinctHistoryCommit();
    await insertText(htmlEditor, " ");
    await ensureDistinctHistoryCommit();
    expect("[name='txt'] .odoo-editor-editable").toHaveInnerHTML("<p>Hello first </p>");

    // Switch to code view
    const node = queryOne(".odoo-editor-editable p");
    setSelection({ anchorNode: node, anchorOffset: 0, focusNode: node, focusOffset: 1 });
    await expandToolbar();
    await contains(".o-we-toolbar button[name='codeview']").click();
    expect("[name='txt'] textarea").toHaveValue("<p>Hello first</p>");

    await contains("[name='txt'] textarea").edit("<p>Yop</p>");
    expect("[name='txt'] textarea").toHaveValue("<p>Yop</p>");

    // Switch to editor
    await contains(".o_codeview_btn").click();
    expect("[name='txt'] .odoo-editor-editable").toHaveInnerHTML("<p> Yop </p>");

    undo(htmlEditor);
    expect("[name='txt'] .odoo-editor-editable").toHaveInnerHTML("<p>Hello first </p>");

    undo(htmlEditor);
    expect("[name='txt'] .odoo-editor-editable").toHaveInnerHTML("<p>Hellofirst </p>");
});

test("edit and save a html field in collaborative should keep the same wysiwyg", async () => {
    patch(Wysiwyg.prototype, {
        setup() {
            super.setup();
            expect.step("Setup Wysiwyg");
        },
    });

    onRpc("partner", "web_save", ({ args }) => {
        const txt = args[1].txt;
        expect(normalizeHTML(txt, stripHistoryIds)).toBe("<p>Hello first</p>");
        expect.step("web_save");
        args[1].txt = txt.replace(
            /\sdata-last-history-commits="[^"]*?"/,
            ' data-last-history-commits="12345"'
        );
    });
    onRpc("/html_editor/get_ice_servers", () => []);
    onRpc("/html_editor/bus_broadcast", (params) => ({ id: 10 }));

    await mountView({
        type: "form",
        resId: 1,
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html" options="{'collaborative': true}"/>
            </form>`,
    });

    setSelectionInHtmlField();
    await insertText(htmlEditor, "Hello ");
    expect("[name='txt'] .odoo-editor-editable").toHaveInnerHTML("<p>Hello first </p>");
    expect.verifySteps(["Setup Wysiwyg"]);

    await clickSave();
    expect.verifySteps(["web_save"]);
});

test("saving after switching tabs with unsaved changes should send the history id known by the server", async () => {
    Partner._records = [{ id: 1, txt: `<p data-last-history-commits="1">first</p>` }];
    onRpc("partner", "web_save", ({ args }) => {
        expect(args[1].txt).toMatch(/data-last-history-commits="1,/);
        expect.step("web_save");
    });
    onRpc("/html_editor/get_ice_servers", () => []);
    onRpc("/html_editor/bus_broadcast", () => ({ id: 10 }));

    await mountView({
        type: "form",
        resId: 1,
        resModel: "partner",
        arch: `
            <form>
                <notebook>
                    <page string="html" name="html">
                        <field name="txt" widget="html" options="{'collaborative': true}"/>
                    </page>
                    <page string="empty" name="empty"/>
                </notebook>
            </form>`,
    });

    setSelectionInHtmlField();
    await insertText(htmlEditor, "a");
    await contains(".o_notebook_headers .nav-link[name='empty']").click();
    expect(".odoo-editor-editable").toHaveCount(0);

    await contains(".o_notebook_headers .nav-link[name='html']").click();
    setSelectionInHtmlField();
    await insertText(htmlEditor, "b");
    await clickSave();
    expect.verifySteps(["web_save"]);
});

test("deleting a record with a collaborative html field should not broadcast without peers", async () => {
    onRpc("/html_editor/get_ice_servers", () => []);
    onRpc("/html_editor/bus_broadcast", () => expect.step("bus_broadcast"));

    await mountView({
        type: "form",
        resModel: "partner",
        resId: 1,
        resIds: [1, 2],
        actionMenus: {},
        arch: `
            <form>
                <field name="txt" widget="html" options="{'collaborative': true}"/>
            </form>`,
    });

    await toggleActionMenu();
    await toggleMenuItem("Delete");
    await clickModalButton({ text: "Delete" });
    expect.verifySteps([]);
});

test("'checklist' command is not available when 'allowChecklist' = false", async () => {
    await mountView({
        type: "form",
        resId: 1,
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html" options="{'allowChecklist': false}"/>
            </form>`,
    });
    setSelectionInHtmlField();
    await insertText(htmlEditor, "/chec");
    await waitFor(".o-we-powerbox");
    expect(queryAllTexts(".o-we-command-name")).not.toInclude("Checklist");
});

test("'checklist' toolbar option is not available when 'allowChecklist' = false", async () => {
    await mountView({
        type: "form",
        resId: 1,
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html" options="{'allowChecklist': false}"/>
            </form>`,
    });
    const node = queryOne(".odoo-editor-editable p");
    setSelection({ anchorNode: node, anchorOffset: 0, focusNode: node, focusOffset: 1 });
    await waitFor(".o-we-toolbar");
    await expandToolbar();
    await contains(".o-we-toolbar button[name='list_selector']").click();
    await waitFor(".o-we-toolbar-dropdown");
    expect("button[name='checklist']").toHaveCount(0);
});

test("typing '[] ' does not create a checklist when 'allowChecklist' is false", async () => {
    Partner._records = [
        {
            id: 1,
            txt: "<p><br></p>",
        },
    ];
    await mountView({
        type: "form",
        resId: 1,
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html" options="{'allowChecklist': false}"/>
            </form>`,
    });
    setSelectionInHtmlField();
    await insertText(htmlEditor, "[] ");
    expect(queryOne(".odoo-editor-editable")).toHaveInnerHTML("<p>[] </p>");
});

test("should not paste checklist when allowchecklist is false", async () => {
    Partner._records = [
        {
            id: 1,
            txt: "<p><br></p>",
        },
    ];
    await mountView({
        type: "form",
        resId: 1,
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html" options="{'allowChecklist': false}"/>
            </form>`,
    });
    setSelectionInHtmlField();
    pasteOdooEditorHtml(
        htmlEditor,
        `<ul class="o_checklist"><li><div class="o-paragraph">1</div><ul class="o_checklist"><li><div class="o-paragraph">2</div><ul class="o_checklist"><li>3</li></ul></li></ul></li></ul>`
    );
    expect(queryOne(".odoo-editor-editable")).toHaveInnerHTML(
        `<div class="o-paragraph">1</div><div class="o-paragraph">2</div><div class="o-paragraph">3</div>`
    );
    pasteHtml(
        htmlEditor,
        `<ul class="o_checklist"><li><div class="o-paragraph">1</div><ul class="o_checklist"><li><div class="o-paragraph">2</div><ul class="o_checklist"><li>3</li></ul></li></ul></li></ul>`
    );
    expect(queryOne(".odoo-editor-editable")).toHaveInnerHTML(
        `<div class="o-paragraph">1</div><div class="o-paragraph">2</div><div class="o-paragraph">31</div><div class="o-paragraph">2</div><div class="o-paragraph">3</div>`
    );
});

describe("sandbox", () => {
    const recordWithComplexHTML = {
        id: 1,
        txt: `
    <!DOCTYPE HTML>
    <html xml:lang="en" lang="en">
        <head>
            <meta http-equiv="Content-Type" content="text/html; charset=UTF-8"/>
            <meta name="format-detection" content="telephone=no"/>
            <style type="text/css">
                body {
                    color: blue;
                }
            </style>
        </head>
        <body>
            Hello
        </body>
    </html>
    `,
    };

    function getSandboxContent(content) {
        return `
        <!DOCTYPE HTML>
        <html xml:lang="en" lang="en">
            <head>
                <meta http-equiv="Content-Type" content="text/html; charset=UTF-8"/>
                <meta name="format-detection" content="telephone=no"/>
                <style type="text/css"></style>
            </head>
            <body>
                ${content}
            </body>
        </html>
        `;
    }
    test("complex html is automatically in sandboxed preview mode", async () => {
        Partner._records = [recordWithComplexHTML];
        await mountView({
            type: "form",
            resId: 1,
            resModel: "partner",
            arch: `
                <form>
                    <field name="txt" widget="html"/>
                </form>`,
        });
        expect(
            `.o_field_html[name="txt"] iframe[sandbox="allow-same-origin allow-popups allow-popups-to-escape-sandbox"]`
        ).toHaveCount(1);
    });

    test("readonly sandboxed preview", async () => {
        Partner._records = [recordWithComplexHTML];
        await mountView({
            type: "form",
            resId: 1,
            resModel: "partner",
            arch: `
                <form string="Partner">
                    <field name="txt" widget="html" readonly="1" options="{'sandboxedPreview': true}"/>
                </form>`,
        });

        const readonlyIframe = queryOne(
            '.o_field_html[name="txt"] iframe[sandbox="allow-same-origin allow-popups allow-popups-to-escape-sandbox"]'
        );
        expect(readonlyIframe.contentDocument.body).toHaveText("Hello");
        expect(
            readonlyIframe.contentWindow.getComputedStyle(readonlyIframe.contentDocument.body).color
        ).toBe("rgb(0, 0, 255)");
        expect("#codeview-btn-group > button").toHaveCount(0, {
            message: "Codeview toggle should not be possible in readonly mode.",
        });
    });

    function htmlDocumentTextTemplate(text, color) {
        return unformat(`
        <html>
            <head>
                <style>
                    body {
                        color: ${color};
                    }
                </style>
            </head>
            <body>
                ${text}
            </body>
        </html>
        `);
    }

    test("sandboxed preview display and editing", async () => {
        Partner._records = [
            {
                id: 1,
                txt: htmlDocumentTextTemplate("Hello", "red"),
            },
        ];
        onRpc("partner", "web_save", ({ args }) => {
            expect(args[1].txt).toBe(htmlDocumentTextTemplate("Hi", "blue"));
            expect.step("web_save");
        });
        await mountView({
            type: "form",
            resId: 1,
            resModel: "partner",
            arch: `
                <form>
                    <sheet>
                        <notebook>
                                <page string="Body" name="body">
                                    <field name="txt" widget="html" options="{'sandboxedPreview': true}"/>
                                </page>
                        </notebook>
                    </sheet>
                </form>`,
        });

        // check original displayed content
        let iframe = queryOne(
            '.o_field_html[name="txt"] iframe[sandbox="allow-same-origin allow-popups allow-popups-to-escape-sandbox"]'
        );
        expect(`.o_form_button_save`).not.toBeVisible();
        expect(iframe.contentDocument.body).toHaveText("Hello");
        expect(
            iframe.contentDocument.head.querySelector("style").textContent.trim().replace(/\s/g, "")
        ).toBe("body{color:red;}", {
            message: "Head nodes should remain unaltered in the head",
        });
        expect(iframe.contentWindow.getComputedStyle(iframe.contentDocument.body).color).toBe(
            "rgb(255, 0, 0)"
        );
        expect("#codeview-btn-group > button").toHaveCount(1);

        // switch to XML editor and edit
        await contains("#codeview-btn-group > button").click();
        expect('.o_field_html[name="txt"] textarea').toHaveCount(1);

        await contains('.o_field_html[name="txt"] textarea').edit(
            htmlDocumentTextTemplate("Hi", "blue")
        );
        expect(`.o_form_button_save`).toBeVisible();

        // check displayed content after edit
        await contains("#codeview-btn-group > button").click();
        iframe = queryOne(
            '.o_field_html[name="txt"] iframe[sandbox="allow-same-origin allow-popups allow-popups-to-escape-sandbox"]'
        );
        await animationFrame();
        expect(iframe.contentDocument.body).toHaveText("Hi");
        expect(
            iframe.contentDocument.head.querySelector("style").textContent.trim().replace(/\s/g, "")
        ).toBe("body{color:blue;}", {
            message: "Head nodes should remain unaltered in the head",
        });
        expect(iframe.contentWindow.getComputedStyle(iframe.contentDocument.body).color).toBe(
            "rgb(0, 0, 255)"
        );

        await contains(".o_form_button_save").click();
        expect.verifySteps(["web_save"]);
    });

    test("switch page after editing html with code editor", async () => {
        Partner._records = [
            {
                id: 1,
                txt: htmlDocumentTextTemplate("Hello", "red"),
            },
            {
                id: 2,
                txt: htmlDocumentTextTemplate("Bye", "green"),
            },
        ];
        onRpc("partner", "web_save", ({ args }) => {
            expect(args[1].txt).toBe(htmlDocumentTextTemplate("Hi", "blue"));
            expect.step("web_save");
        });
        await mountView({
            type: "form",
            resId: 1,
            resIds: [1, 2],
            resModel: "partner",
            arch: `
                <form>
                    <sheet>
                        <notebook>
                                <page string="Body" name="body">
                                    <field name="txt" widget="html" options="{'sandboxedPreview': true}"/>
                                </page>
                        </notebook>
                    </sheet>
                </form>`,
        });

        // switch to XML editor and edit
        await contains("#codeview-btn-group > button").click();
        expect('.o_field_html[name="txt"] textarea').toHaveValue(
            htmlDocumentTextTemplate("Hello", "red")
        );

        await contains('.o_field_html[name="txt"] textarea').edit(
            htmlDocumentTextTemplate("Hi", "blue")
        );
        expect(`.o_form_button_save`).toBeVisible();
        expect('.o_field_html[name="txt"] textarea').toHaveValue(
            htmlDocumentTextTemplate("Hi", "blue")
        );

        await contains(`.o_pager_next`).click();
        expect.verifySteps(["web_save"]);
        expect(`.o_form_button_save`).not.toBeVisible();
        expect('.o_field_html[name="txt"] textarea').toHaveValue(
            htmlDocumentTextTemplate("Bye", "green")
        );

        await contains(`.o_pager_previous`).click();
        expect('.o_field_html[name="txt"] textarea').toHaveValue(
            htmlDocumentTextTemplate("Hi", "blue")
        );
    });

    test("sanboxed preview mode not automatically enabled for regular values", async () => {
        Partner._records = [
            {
                id: 1,
                txt: `
                <body>
                    <p>Hello</p>
                </body>
            `,
            },
        ];

        await mountView({
            type: "form",
            resId: 1,
            resModel: "partner",
            arch: `
                <form>
                    <field name="txt" widget="html"/>
                </form>`,
        });
        expect(`.o_field_html[name="txt"] iframe[sandbox]`).toHaveCount(0);
        expect(`.o_field_html[name="txt"] iframe[sandbox]`).toHaveCount(0);
    });

    test("sandboxed preview option applies even for simple text", async () => {
        Partner._records = [
            {
                id: 1,
                txt: `
                    Hello
                `,
            },
        ];
        await mountView({
            type: "form",
            resId: 1,
            resModel: "partner",
            arch: `
                    <form>
                    <field name="txt" widget="html" options="{'sandboxedPreview': true}"/>
                    </form>`,
        });
        expect(
            `.o_field_html[name="txt"] iframe[sandbox="allow-same-origin allow-popups allow-popups-to-escape-sandbox"]`
        ).toHaveCount(1);
    });

    test("links should open on a new tab in sandboxedPreview", async () => {
        Partner._records = [
            {
                id: 1,
                txt: getSandboxContent(`
                    <div>
                        <p>first</p>
                        <a href="/contactus">Relative link</a>
                        <a href="${location.origin}/contactus">Internal link</a>
                        <a href="https://google.com">External link</a>
                    </div>`),
            },
            {
                id: 2,
                txt: getSandboxContent(`
                    <div>
                        <p>second</p>
                        <a href="/contactus2">Relative link</a>
                        <a href="${location.origin}/contactus2">Internal link</a>
                        <a href="https://google2.com">External link</a>
                    </div>`),
            },
        ];

        await mountView({
            type: "form",
            resId: 1,
            resIds: [1, 2],
            resModel: "partner",
            arch: `
                <form>
                    <field name="txt" widget="html" readonly="1" options="{'sandboxedPreview': true}"/>
                </form>`,
        });

        let readonlyIframe = queryOne('.o_field_html[name="txt"] iframe');
        expect(readonlyIframe.contentDocument.body.querySelector("p")).toHaveText("first");
        for (const link of readonlyIframe.contentDocument.body.querySelectorAll("a")) {
            expect(link.getAttribute("target")).toBe("_blank");
            expect(link.getAttribute("rel")).toBe("noreferrer noopener");
        }

        await contains(`.o_pager_next`).click();
        readonlyIframe = queryOne('.o_field_html[name="txt"] iframe');
        expect(readonlyIframe.contentDocument.body.querySelector("p")).toHaveText("second");
        for (const link of readonlyIframe.contentDocument.body.querySelectorAll("a")) {
            expect(link.getAttribute("target")).toBe("_blank");
            expect(link.getAttribute("rel")).toBe("noreferrer noopener");
        }
    });

    test("html field in readonly updated by onchange in sandboxedPreview", async () => {
        Partner._records = [{ id: 1, name: "first", txt: getSandboxContent("<p>first</p>") }];
        Partner._onChanges = {
            name(record) {
                record.txt = getSandboxContent(`<p>${record.name}</p>`);
            },
        };
        await mountView({
            type: "form",
            resId: 1,
            resIds: [1, 2],
            resModel: "partner",
            arch: `
                <form>
                    <field name="name"/>
                    <field name="txt" widget="html" readonly="1"/>
                </form>`,
        });

        let readonlyIframe = queryOne('.o_field_html[name="txt"] iframe');
        expect(readonlyIframe.contentDocument.body).toHaveInnerHTML(`<p>first</p>`);

        await contains(`.o_field_widget[name=name] input`).edit("hello");
        readonlyIframe = queryOne('.o_field_html[name="txt"] iframe');
        expect(readonlyIframe.contentDocument.body).toHaveInnerHTML(`<p>hello</p>`);
    });

    test("readonly with cssReadonly", async () => {
        Partner._records = [
            {
                id: 1,
                txt: `<p>Hello</p>
        `,
            },
        ];

        patch(assets, {
            async getBundle(name) {
                expect.step(name);
                return {
                    cssLibs: ["testCSS"],
                    jsLibs: [],
                };
            },
        });

        await mountView({
            type: "form",
            resId: 1,
            resModel: "partner",
            arch: `
                <form string="Partner">
                    <field name="txt" widget="html" readonly="1" options="{'cssReadonly': 'template.assets'}"/>
                </form>`,
        });

        const readonlyIframe = queryOne('.o_field_html[name="txt"] iframe');
        expect(
            readonlyIframe.contentDocument.head.querySelector(`link[href='testCSS']`)
        ).toHaveCount(1);
        expect(readonlyIframe.contentDocument.body).toHaveInnerHTML(
            `<div id="iframe_target"> <p> Hello </p> </div>`
        );
        expect.verifySteps(["template.assets"]);
    });

    test("click on next/previous page when readonly with cssReadonly ", async () => {
        await mountView({
            type: "form",
            resId: 1,
            resIds: [1, 2],
            resModel: "partner",
            arch: `
                <form string="Partner">
                    <field name="txt" widget="html" readonly="1" options="{'cssReadonly': 'template.assets'}"/>
                </form>`,
        });

        let readonlyIframe = queryOne('.o_field_html[name="txt"] iframe');
        expect(readonlyIframe.contentDocument.body).toHaveInnerHTML(
            `<div id="iframe_target"> <p> first </p> </div>`
        );

        await contains(`.o_pager_next`).click();
        readonlyIframe = queryOne('.o_field_html[name="txt"] iframe');
        expect(readonlyIframe.contentDocument.body).toHaveInnerHTML(
            `<div id="iframe_target"> <p> second </p> </div>`
        );
    });
});

describe("direction config", () => {
    test("ltr direction", async () => {
        defineParams({
            lang_parameters: {
                direction: "ltr",
            },
        });
        await mountView({
            type: "form",
            resId: 1,
            resModel: "partner",
            arch: `
            <form>
                <field name="txt" widget="html"/>
            </form>`,
        });
        expect(".odoo-editor-editable").toHaveAttribute("dir", "ltr");
        const node = queryOne(".odoo-editor-editable p");
        setSelection({ anchorNode: node.firstChild, anchorOffset: 0 });
        await insertText(htmlEditor, "/Switchdirection");
        await animationFrame();
        expect(queryAllTexts(".o-we-command-name")).toEqual(["Switch direction"]);
        await press("Enter");
        expect(".odoo-editor-editable p").toHaveAttribute("dir", "rtl");
    });

    test("rtl direction", async () => {
        defineParams({
            lang_parameters: {
                direction: "rtl",
            },
        });
        await mountView({
            type: "form",
            resId: 1,
            resModel: "partner",
            arch: `
            <form>
                <field name="txt" widget="html"/>
            </form>`,
        });
        expect(".odoo-editor-editable").toHaveAttribute("dir", "rtl");
        const node = queryOne(".odoo-editor-editable p");
        setSelection({ anchorNode: node.firstChild, anchorOffset: 0 });
        await insertText(htmlEditor, "/Switchdirection");
        await animationFrame();
        expect(queryAllTexts(".o-we-command-name")).toEqual(["Switch direction"]);
        await press("Enter");
        expect(".odoo-editor-editable p").toHaveAttribute("dir", "ltr");
    });
});

describe("save image", () => {
    function pasteFile(editor, file) {
        const clipboardData = new DataTransfer();
        clipboardData.items.add(file);
        const pasteEvent = new ClipboardEvent("paste", { clipboardData, bubbles: true });
        editor.editable.dispatchEvent(pasteEvent);
    }

    function createBase64ImageFile(base64ImageData) {
        const binaryImageData = atob(base64ImageData);
        const uint8Array = new Uint8Array(binaryImageData.length);
        for (let i = 0; i < binaryImageData.length; i++) {
            uint8Array[i] = binaryImageData.charCodeAt(i);
        }
        return new File([uint8Array], "test_image.png", { type: "image/png" });
    }

    test("Ensure that urgentSave works even with modified image to save", async () => {
        expect.assertions(5);
        Partner._records = [
            {
                id: 1,
                txt: "<p class='test_target'><br></p>",
            },
        ];
        let sendBeaconDef;
        mockSendBeacon((route, blob) => {
            blob.text().then((r) => {
                const { params } = JSON.parse(r);
                const { args, model } = params;
                if (route === "/web/dataset/call_kw/partner/web_save" && model === "partner") {
                    if (writeCount === 0) {
                        // Save normal value without image.
                        expect(args[1].txt).toBe(`<p class="test_target">a</p>`);
                    } else if (writeCount === 1) {
                        // Save image with unfinished modification changes.
                        expect(args[1].txt).toBe(imageContainerHTML);
                    } else if (writeCount === 2) {
                        // Save the modified image.
                        expect(args[1].txt).toBe(getImageContainerHTML(newImageSrc, false));
                    } else {
                        // Fail the test if too many write are called.
                        throw new Error("Write should only be called 3 times during this test");
                    }
                    writeCount += 1;
                }
                sendBeaconDef.resolve();
            });
            return true;
        });

        let formController;
        // Patch to get the controller instance.
        patch(FormController.prototype, {
            setup() {
                super.setup(...arguments);
                formController = this;
            },
        });

        const imageRecord = IrAttachment._records[0];
        // Method to get the html of a cropped image.
        const getImageContainerHTML = (src, isModified) =>
            `
            <p>
                <img
                    class="img img-fluid o_we_custom_image o_we_image_cropped${
                        isModified ? " o_modified_image_to_save" : ""
                    }"
                    data-attachment-id="${imageRecord.id}"
                    data-original-id="${imageRecord.id}"
                    data-original-src="${imageRecord.image_src}"
                    data-mimetype="image/png"
                    data-width="50"
                    data-height="50"
                    data-scale-x="1"
                    data-scale-y="1"
                    data-aspect-ratio="0/0"
                    src="${src}"
                >
                <br>
            </p>
        `
                .replace(/(?:\s|(?:\r\n))+/g, " ")
                .replace(/\s?(<|>)\s?/g, "$1");
        // Promise to resolve when we want the response of the modify_image RPC.
        const modifyImagePromise = Promise.withResolvers();
        let writeCount = 0;
        let modifyImageCount = 0;
        // Valid base64 encoded image in its transitory modified state.
        const imageContainerHTML = getImageContainerHTML(
            "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAgAAAAIAQMAAAD+wSzIAAAABlBMVEX///+/v7+jQ3Y5AAAADklEQVQI12P4AIX8EAgALgAD/aNpbtEAAAAASUVORK5CYII",
            true
        );
        // New src URL to assign to the image when the modification is
        // "registered".
        const newImageSrc = "/web/image/1234/cropped_transparent.png";
        onRpc("web_save", () => {
            throw new Error("web_save should only be called through sendBeacon");
        });
        onRpc(`/html_editor/modify_image/${imageRecord.id}`, async (request) => {
            if (modifyImageCount === 0) {
                const { params } = await request.json();
                expect(params.res_model).toBe("partner");
                expect(params.res_id).toBe(1);
                await modifyImagePromise.promise;
                modifyImageCount++;
                const res = { original: newImageSrc };
                return res;
            } else {
                // Fail the test if too many modify_image are called.
                throw new Error("The image should only have been modified once during this test");
            }
        });
        await mountView({
            type: "form",
            resId: 1,
            resModel: "partner",
            arch: `
            <form>
                <field name="txt" widget="html"/>
            </form>`,
        });

        // Simulate an urgent save without any image in the content.
        sendBeaconDef = Promise.withResolvers();
        setSelectionInHtmlField(".test_target");
        await insertText(htmlEditor, "a");
        htmlEditor.shared.history.commit();
        await formController.beforeUnload();
        await sendBeaconDef.promise;
        await microTick();

        // Replace the empty paragraph with a paragrah containing an unsaved
        // modified image
        const imageContainerElement = parseHTML(htmlEditor.document, imageContainerHTML).firstChild;
        const paragraph = htmlEditor.editable.querySelector(".test_target");
        htmlEditor.editable.replaceChild(imageContainerElement, paragraph);
        htmlEditor.shared.history.commit();

        // Simulate an urgent save before the end of the RPC roundtrip for the
        // image.
        sendBeaconDef = Promise.withResolvers();
        await formController.beforeUnload();
        await sendBeaconDef.promise;

        // Resolve the image modification (simulate end of RPC roundtrip).
        modifyImagePromise.resolve();
        await modifyImagePromise.promise;
        await waitFor(`img[src="${newImageSrc}"]`);

        // Simulate the last urgent save, with the modified image.
        sendBeaconDef = Promise.withResolvers();
        await formController.beforeUnload();
        await sendBeaconDef.promise;
    });

    test("Pasted/dropped images are converted to attachments on save", async () => {
        Partner._records = [
            {
                id: 1,
                txt: "<p class='test_target'><br></p>",
            },
        ];
        onRpc("/html_editor/attachment/add_data", async (request) => {
            const { params } = await request.json();
            const { res_id, res_model } = params;
            expect.step(`add_data: ${res_model} ${res_id}`);
            return {
                image_src: "/test_image_url.png",
                access_token: "1234",
                public: false,
            };
        });

        await mountView({
            type: "form",
            resId: 1,
            resModel: "partner",
            arch: `
                <form>
                    <field name="txt" widget="html"/>
                </form>`,
        });
        setSelectionInHtmlField(".test_target");

        // Paste image.
        pasteFile(
            htmlEditor,
            createBase64ImageFile(
                "iVBORw0KGgoAAAANSUhEUgAAAAgAAAAIAQMAAAD+wSzIAAAABlBMVEX///+/v7+jQ3Y5AAAADklEQVQI12P4AIX8EAgALgAD/aNpbtEAAAAASUVORK5CYII"
            )
        );
        await waitFor("img");
        const img = htmlEditor.editable.querySelector("img");
        expect(img.src.startsWith("data:image/png;base64,")).toBe(true);
        expect(img).toHaveClass("o_b64_image_to_save");

        // Save changes.
        await contains(".o_form_button_save").click();
        expect(img.getAttribute("src")).toBe("/test_image_url.png?access_token=1234");
        expect(img).not.toHaveClass("o_b64_image_to_save");
        expect.verifySteps(["add_data: partner 1"]);
    });

    test("Pasted/dropped images are converted once to attachments on save with slow network", async () => {
        Partner._records = [
            {
                id: 1,
                txt: "<p class='test_target'><br></p>",
            },
        ];

        const def = Promise.withResolvers();
        onRpc("/html_editor/attachment/add_data", async (request) => {
            const { params } = await request.json();
            const { res_id, res_model } = params;
            expect.step(`add_data-start: ${res_model} ${res_id}`);
            await def.promise;
            expect.step(`add_data-end: ${res_model} ${res_id}`);
            return {
                image_src: "/test_image_url.png",
                access_token: "1234",
                public: false,
            };
        });

        onRpc("partner", "web_save", ({ args }) => {
            expect.step("web_save");
            expect(args[1].txt).toBe(
                `<p class="test_target"><img class="img-fluid" data-file-name="test_image.png" src="/test_image_url.png?access_token=1234"></p>`
            );
        });

        await mountView({
            type: "form",
            resId: 1,
            resModel: "partner",
            arch: `
                <form>
                    <field name="txt" widget="html"/>
                </form>`,
        });
        setSelectionInHtmlField(".test_target");

        // Paste image.
        pasteFile(
            htmlEditor,
            createBase64ImageFile(
                "iVBORw0KGgoAAAANSUhEUgAAAAgAAAAIAQMAAAD+wSzIAAAABlBMVEX///+/v7+jQ3Y5AAAADklEQVQI12P4AIX8EAgALgAD/aNpbtEAAAAASUVORK5CYII"
            )
        );
        await waitFor("img");
        const img = htmlEditor.editable.querySelector("img");
        expect(img.src.startsWith("data:image/png;base64,")).toBe(true);
        expect(img).toHaveClass("o_b64_image_to_save");

        // Save changes.
        await contains(".o_form_button_save").click();
        expect(img.src.startsWith("data:image/png;base64,")).toBe(true);
        expect(img).toHaveClass("o_b64_image_to_save");

        def.resolve();
        await tick();
        expect(img.getAttribute("src")).toBe("/test_image_url.png?access_token=1234");
        expect(img).not.toHaveClass("o_b64_image_to_save");

        expect.verifySteps(["add_data-start: partner 1", "add_data-end: partner 1", "web_save"]);
    });

    test("Pasted/dropped images are converted once to attachments on switch page with slow network", async () => {
        Partner._records = [
            {
                id: 1,
                txt: "<p class='test_target'><br></p>",
            },
            {
                id: 2,
                txt: "<p class='test_target_2'><br></p>",
            },
        ];

        const def = Promise.withResolvers();
        onRpc("/html_editor/attachment/add_data", async (request) => {
            const { params } = await request.json();
            const { res_id, res_model } = params;
            expect.step(`add_data-start: ${res_model} ${res_id}`);
            await def.promise;
            expect.step(`add_data-end: ${res_model} ${res_id}`);
            return {
                image_src: "/test_image_url.png",
                access_token: "1234",
                public: false,
            };
        });

        onRpc("partner", "web_save", ({ args }) => {
            expect.step("web_save");
            expect(args[1].txt).toBe(
                `<p class="test_target"><img class="img-fluid" data-file-name="test_image.png" src="/test_image_url.png?access_token=1234"></p>`
            );
        });

        await mountView({
            type: "form",
            resId: 1,
            resIds: [1, 2],
            resModel: "partner",
            arch: `
                <form>
                    <field name="txt" widget="html"/>
                </form>`,
        });
        setSelectionInHtmlField(".test_target");

        // Paste image.
        pasteFile(
            htmlEditor,
            createBase64ImageFile(
                "iVBORw0KGgoAAAANSUhEUgAAAAgAAAAIAQMAAAD+wSzIAAAABlBMVEX///+/v7+jQ3Y5AAAADklEQVQI12P4AIX8EAgALgAD/aNpbtEAAAAASUVORK5CYII"
            )
        );
        await waitFor("img");
        const img = htmlEditor.editable.querySelector("img");
        expect(img.src.startsWith("data:image/png;base64,")).toBe(true);
        expect(img).toHaveClass("o_b64_image_to_save");

        // Save changes.
        await contains(".o_pager_next").click();
        expect(img.src.startsWith("data:image/png;base64,")).toBe(true);
        expect(img).toHaveClass("o_b64_image_to_save");
        expect(".test_target_2").toHaveCount(0);

        def.resolve();
        await animationFrame();

        expect(".test_target_2").toHaveCount(1);
        expect.verifySteps(["add_data-start: partner 1", "add_data-end: partner 1", "web_save"]);
    });

    test("Pasted/dropped images are converted to attachments without access_token on save", async () => {
        Partner._records = [
            {
                id: 1,
                txt: "<p class='test_target'><br></p>",
            },
        ];
        onRpc("/html_editor/attachment/add_data", async (request) => {
            const { params } = await request.json();
            const { res_id, res_model } = params;
            expect.step(`add_data: ${res_model} ${res_id}`);
            return {
                image_src: "/test_image_url.png",
                id: 123,
                public: false,
            };
        });

        onRpc("ir.attachment", "generate_access_token", ({ args }) => {
            expect.step(`generate_access_token: ${args}`);
            return ["12345"];
        });

        await mountView({
            type: "form",
            resId: 1,
            resModel: "partner",
            arch: `
                <form>
                    <field name="txt" widget="html"/>
                </form>`,
        });
        setSelectionInHtmlField(".test_target");

        // Paste image.
        pasteFile(
            htmlEditor,
            createBase64ImageFile(
                "iVBORw0KGgoAAAANSUhEUgAAAAgAAAAIAQMAAAD+wSzIAAAABlBMVEX///+/v7+jQ3Y5AAAADklEQVQI12P4AIX8EAgALgAD/aNpbtEAAAAASUVORK5CYII"
            )
        );
        await waitFor("img");
        const img = htmlEditor.editable.querySelector("img");
        expect(img.src.startsWith("data:image/png;base64,")).toBe(true);
        expect(img).toHaveClass("o_b64_image_to_save");

        // Save changes.
        await contains(".o_form_button_save").click();
        expect(img.getAttribute("src")).toBe("/test_image_url.png?access_token=12345");
        expect(img).not.toHaveClass("o_b64_image_to_save");
        expect.verifySteps(["add_data: partner 1", "generate_access_token: 123"]);
    });

    test("Ensure a traceback is not raised when hiding an HtmlField with unsaved images", async () => {
        Partner._records = [
            {
                id: 1,
                txt: "<p class='test_target'><br></p>",
            },
        ];

        onRpc("/html_editor/attachment/add_data", async (request) => {
            const { params } = await request.json();
            const { res_id, res_model } = params;
            expect.step(`add_data-start: ${res_model} ${res_id}`);
            // add a delay to emulate saving a big image.
            await delay(50);
            expect.step(`add_data-end: ${res_model} ${res_id}`);
            return {
                image_src: "/test_image_url.png",
                access_token: "1234",
                public: false,
            };
        });

        await mountView({
            type: "form",
            resId: 1,
            resModel: "partner",
            arch: `
            <form>
                <notebook>
                    <page string="html" name="html">
                        <field name="txt" widget="html"/>
                    </page>
                    <page string="empty" name="empty"/>
                </notebook>
            </form>`,
        });
        setSelectionInHtmlField(".test_target");

        // Paste image.
        pasteFile(
            htmlEditor,
            createBase64ImageFile(
                "iVBORw0KGgoAAAANSUhEUgAAAAgAAAAIAQMAAAD+wSzIAAAABlBMVEX///+/v7+jQ3Y5AAAADklEQVQI12P4AIX8EAgALgAD/aNpbtEAAAAASUVORK5CYII"
            )
        );
        await waitFor("img");
        const b64img = htmlEditor.editable.querySelector("img");
        expect(b64img.src.startsWith("data:image/png;base64,")).toBe(true);
        expect(b64img).toHaveClass("o_b64_image_to_save");

        // Switch tab, this should trigger the image save.
        await contains(".o_notebook_headers .nav-link:not(.active)[name='empty']").click();
        await waitFor(".o_notebook_headers .nav-link.active[name='empty']");
        // Reswitch tab, and check the image was saved properly.
        await contains(".o_notebook_headers .nav-link:not(.active)[name='html']").click();
        await waitFor(".o_notebook_headers .nav-link.active[name='html']");
        await waitFor(".odoo-editor-editable", { timeout: 1500 });
        const savedImg = htmlEditor.editable.querySelector("img");
        expect(savedImg.getAttribute("src")).toBe("/test_image_url.png?access_token=1234");
        expect(savedImg).not.toHaveClass("o_b64_image_to_save");

        expect.verifySteps(["add_data-start: partner 1", "add_data-end: partner 1"]);
    });

    test("Hiding an HtmlField while its images are being saved keeps the change", async () => {
        Partner._fields.hide = fields.Boolean();
        Partner._records = [{ id: 1, txt: "<p class='test_target'><br></p>" }];
        const addData = Promise.withResolvers();
        onRpc("/html_editor/attachment/add_data", async () => {
            await addData.promise;
            return { image_src: "/test_image_url.png", access_token: "1234", public: false };
        });
        await mountView({
            type: "form",
            resId: 1,
            resModel: "partner",
            arch: `
            <form>
                <field name="hide"/>
                <field name="txt" widget="html" invisible="hide"/>
            </form>`,
        });
        setSelectionInHtmlField(".test_target");
        pasteFile(
            htmlEditor,
            createBase64ImageFile(
                "iVBORw0KGgoAAAANSUhEUgAAAAgAAAAIAQMAAAD+wSzIAAAABlBMVEX///+/v7+jQ3Y5AAAADklEQVQI12P4AIX8EAgALgAD/aNpbtEAAAAASUVORK5CYII"
            )
        );
        await waitFor("img");
        await contains(".o_field_widget[name='hide'] input").check();
        await expectElementCount(".o_field_html", 0);
        addData.resolve();
        await contains(".o_field_widget[name='hide'] input").uncheck();
        await expectElementCount(
            ".odoo-editor-editable img[src='/test_image_url.png?access_token=1234']",
            1
        );
    });

    test("Hiding the HtmlField of a new record while its images are being saved links them", async () => {
        Partner._fields.hide = fields.Boolean();
        Partner._fields.txt = fields.Html({ default: "<p class='test_target'><br></p>" });
        const addData = Promise.withResolvers();
        onRpc("/html_editor/attachment/add_data", async () => {
            await addData.promise;
            return {
                id: 42,
                image_src: "/test_image_url.png",
                access_token: "1234",
                public: false,
            };
        });
        onRpc("partner", "web_save", ({ kwargs }) => {
            expect.step(`web_save: ${JSON.stringify(kwargs.context.pending_attachment_ids)}`);
        });
        await mountView({
            type: "form",
            resModel: "partner",
            arch: `
            <form>
                <field name="hide"/>
                <field name="txt" widget="html" invisible="hide"/>
            </form>`,
        });
        setSelectionInHtmlField(".test_target");
        pasteFile(
            htmlEditor,
            createBase64ImageFile(
                "iVBORw0KGgoAAAANSUhEUgAAAAgAAAAIAQMAAAD+wSzIAAAABlBMVEX///+/v7+jQ3Y5AAAADklEQVQI12P4AIX8EAgALgAD/aNpbtEAAAAASUVORK5CYII"
            )
        );
        await waitFor("img");
        await contains(".o_field_widget[name='hide'] input").check();
        await expectElementCount(".o_field_html", 0);
        addData.resolve();
        await contains(".o_field_widget[name='hide'] input").uncheck();
        await expectElementCount(
            ".odoo-editor-editable img[src='/test_image_url.png?access_token=1234']",
            1
        );
        await contains(".o_form_button_save").click();
        expect.verifySteps(["web_save: [42]"]);
    });

    test.tags("desktop");
    test("Attachments added on a new record are sent on save", async () => {
        const pngData =
            "iVBORw0KGgoAAAANSUhEUgAAAAgAAAAIAQMAAAD+wSzIAAAABlBMVEX///+/v7+jQ3Y5AAAADklEQVQI12P4AIX8EAgALgAD/aNpbtEAAAAASUVORK5CYII";
        Partner._fields.txt = fields.Html({ default: "<p class='test_target'><br></p>" });
        // x2many of the same model, to discard another record of the model.
        Partner._fields.line_ids = fields.One2many({ relation: "partner" });
        // Attachments listed by the media dialog when it is reopened.
        IrAttachment._records = [
            {
                id: 44,
                name: "44.png",
                mimetype: "image/png",
                type: "binary",
                res_model: "partner",
                res_id: 0,
                image_src: `data:image/png;base64,${pngData}`,
            },
            {
                id: 45,
                name: "45.png",
                mimetype: "image/png",
                type: "binary",
                res_model: "partner",
                res_id: 0,
                image_src: `data:image/png;base64,${pngData}`,
            },
        ];
        onRpc("/html_editor/attachment/add_data", async (request) => {
            const { params } = await request.json();
            // The pasted image (42) is returned as webp so it also goes through
            // `saveModifiedImage`. Uploads are named after their id.
            const [id, mimetype] =
                params.name === "test_image.png"
                    ? [42, "image/webp"]
                    : [parseInt(params.name), "image/png"];
            return {
                id,
                name: params.name,
                mimetype,
                image_src: `/web/image/${id}`,
                access_token: "1234",
                public: false,
            };
        });
        // Modified copy of the pasted image.
        onRpc("/html_editor/modify_image/42", () => ({ original: "/web/image/43", id: 43 }));
        onRpc("/html_editor/attachment/remove", () => ({}));
        onRpc("ir.attachment", "unlink", () => expect.step("unlink"));
        onRpc("partner", "web_save", ({ kwargs }) => {
            const ids = [...kwargs.context.pending_attachment_ids].sort((a, b) => a - b);
            expect.step(`web_save: ${JSON.stringify(ids)}`);
        });
        await mountView({
            type: "form",
            resModel: "partner",
            arch: `
            <form>
                <field name="txt" widget="html"/>
                <field name="line_ids">
                    <list><field name="name"/></list>
                    <form><field name="name"/></form>
                </field>
            </form>`,
        });
        // Paste an image: queued when saved as attachment (42), and its
        // modified copy is queued too (43).
        setSelectionInHtmlField(".test_target");
        pasteFile(htmlEditor, createBase64ImageFile(pngData));
        await waitFor("img");

        // Upload two images from the media dialog: queued on upload (44, 45).
        // A single upload is inserted and closes the dialog.
        for (const name of ["44.png", "45.png"]) {
            htmlEditor.shared.media.openMediaDialog();
            await waitFor(".o_select_media_dialog");
            const fileInput = queryOne(".o_select_media_dialog input.d-none.o_file_input");
            Object.defineProperty(fileInput, "files", {
                value: [new File([], name, { type: "image/png" })],
            });
            manuallyDispatchProgrammaticEvent(fileInput, "change");
            await expectElementCount(".o_select_media_dialog", 0);
        }

        // Reopen the media dialog: it lists the second upload (45) as a pending
        // attachment of the record. Deleting it removes it from the queue, so
        // it is not sent on `web_save`.
        htmlEditor.shared.media.openMediaDialog();
        await waitFor(".o_select_media_dialog img[title='45.png']");
        await click(
            ".o_existing_attachment_cell:has(img[title='45.png']) .o_existing_attachment_remove"
        );
        await contains(".modal-footer .btn-danger").click();
        // The removal succeeded and the image is no longer listed.
        await expectElementCount(".o_select_media_dialog img[title='45.png']", 0);
        await contains(".o_select_media_dialog .btn-close").click();

        // Discard a new x2many line: the model hooks are also called for it,
        // but the pending attachments of the main record must be kept (no
        // "unlink" step).
        await contains(".o_field_x2many_list_row_add button").click();
        await waitFor(".o_dialog .o_form_view");
        await contains(".o_dialog .o_form_button_cancel").click();
        await expectElementCount(".o_dialog", 0);

        // On save, the context holds the pasted image, its modified copy and
        // the kept upload, but not the deleted one.
        await contains(".o_form_button_save").click();
        await expect.waitForSteps(["web_save: [42,43,44]"]);
    });
});

describe("translatable", () => {
    test("should display translate button when html field is translatable", async () => {
        Partner._fields.txt = fields.Html({ string: "txt", translate: true });
        serverState.lang = "en_US";
        serverState.multiLang = true;

        await mountView({
            type: "form",
            resModel: "partner",
            resId: 1,
            arch: /* xml */ `
                <form string="Partner">
                    <sheet>
                        <group>
                            <field name="txt" widget="html"/>
                        </group>
                    </sheet>
                </form>`,
        });

        expect(".o_field_html .btn.o_field_translate").not.toBeVisible();

        // Focus on the editable to make the translate button visible
        await contains(".odoo-editor-editable").click();
        expect(".o_field_html .btn.o_field_translate").toBeVisible();

        // Click away to remove focus
        await contains(".o_form_label").click();
        expect(".o_field_html .btn.o_field_translate").not.toBeVisible();
    });

    test("media uploaded in the translation dialog are linked to the translated record", async () => {
        installLanguages({ en_US: "English", fr_BE: "French (Belgium)" });
        serverState.lang = "en_US";
        Partner._fields.txt = fields.Html({ string: "txt", translate: true });
        onRpc("/html_editor/attachment/add_data", async (request) => {
            const { params } = await request.json();
            expect.step(`add_data: ${params.res_model} ${params.res_id}`);
            return {
                image_src: "/web/image/44.png",
                access_token: "1234",
                public: false,
            };
        });

        await mountView({
            type: "form",
            resModel: "partner",
            resId: 1,
            arch: `<form><field name="txt" widget="html"/></form>`,
        });
        await contains(".odoo-editor-editable").click();
        await contains(".o_field_html .btn.o_field_translate").click();
        await waitFor(".o_translation_dialog .odoo-editor-editable");

        htmlEditor.shared.media.openMediaDialog();
        await waitFor(".o_select_media_dialog");
        const fileInput = queryOne(".o_select_media_dialog input.d-none.o_file_input");
        Object.defineProperty(fileInput, "files", {
            value: [new File([], "44.png", { type: "image/png" })],
        });
        manuallyDispatchProgrammaticEvent(fileInput, "change");
        await expectElementCount(".o_select_media_dialog", 0);
        expect.verifySteps(["add_data: partner 1"]);
    });
});

describe("codeview enabled", () => {
    test("Code view command should be available", async () => {
        await mountView({
            type: "form",
            resId: 1,
            resModel: "partner",
            arch: `
                <form>
                    <field name="txt" widget="html" options="{'codeview': True}"/>
                </form>`,
        });
        const anchorNode = queryOne(`[name='txt'] .odoo-editor-editable p`);
        setSelection({ anchorNode, anchorOffset: 0 });
        await insertText(htmlEditor, "/code");
        await waitFor(".o-we-powerbox");
        expect(queryAllTexts(".o-we-command-name")).toInclude("Code");
    });

    test("Video tab in media dialog should be available when codeview enabled", async () => {
        await mountView({
            type: "form",
            resId: 1,
            resModel: "partner",
            arch: `
                <form>
                    <field name="txt" widget="html" options="{'codeview': True}"/>
                </form>`,
        });
        const anchorNode = queryOne(`[name='txt'] .odoo-editor-editable p`);
        setSelection({ anchorNode, anchorOffset: 0 });
        await insertText(htmlEditor, "/video");
        await waitFor(".o-we-powerbox");
        await click(".o-we-powerbox .o-we-command-name:contains('Media')");
        await waitFor(".o_select_media_dialog");
        expect(".o_select_media_dialog .nav-link:contains('Videos')").toHaveCount(1);
    });
});

test("should always have a block before a Table of Contents", async () => {
    Partner._records = [
        {
            id: 1,
            txt: `<h1>first</h1>`,
        },
    ];
    await mountView({
        type: "form",
        resId: 1,
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html"/>
            </form>`,
    });
    setSelectionInHtmlField("h1");
    await insertText(htmlEditor, "/tableofcontents");
    await waitFor(".o-we-powerbox");
    expect(queryAllTexts(".o-we-command-name")[0]).toBe("Table of Contents");
    await press("Enter");
    await animationFrame();
    const firstChild = htmlEditor.editable.firstChild;
    expect(firstChild.getAttribute("data-embedded")).not.toBe("tableOfContent");
    expect(firstChild).toHaveOuterHTML(
        '<div class="o-paragraph" data-selection-placeholder="" style="margin: 8px 0px -9px;"><br></div>'
    );
});

test.tags("desktop");
test("should not open icon toolbar when creating table of contents inside a list", async () => {
    Partner._records = [
        {
            id: 1,
            txt: `<ol><li><br></li></ol>`,
        },
    ];
    await mountView({
        type: "form",
        resId: 1,
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html"/>
            </form>`,
    });
    setSelectionInHtmlField("li");
    await insertText(htmlEditor, "/tableofcontents");
    await waitFor(".o-we-powerbox");
    expect(queryAllTexts(".o-we-command-name")[0]).toBe("Table of Contents");
    await press("Enter");
    await animationFrame();
    setSelectionInHtmlField("li");
    await advanceTime(200);
    await expectElementCount(".o-we-toolbar", 0);
});

test("html field is forced readonly in list views", async () => {
    await mountView({
        type: "list",
        resModel: "partner",
        arch: `
            <list>
                <field name="name"/>
                <field name="txt" widget="html"/>
            </list>`,
    });

    expect(".odoo-editor-editable").toHaveCount(0);
    expect(`[name="txt"] .o_readonly`).toHaveCount(2);
    expect(queryAllTexts(`[name="txt"] .o_readonly`)).toEqual(["first", "second"]);
});

test("should not render xml template as html in specific invalid cases", async () => {
    var values = [
        [`<table><tr><td><t></t></td></tr></table>`, true],
        [`<t><table><tr><td></td></tr></table></t>`, true],
        [`<table><t><tr><td></td></tr></t></table>`, false],
        [`<table><tr><t><td></td></t></tr></table>`, false],
        [`<table><tr><t><td></td></t></tr></table>`, false],
        [`<table><tr><td><table><t/></table></td></tr></table>`, false],
    ];
    for (const [xmlString, expected] of values) {
        var isValid = canRenderAsHTML(xmlString);
        expect(isValid).toBe(expected);
    }
});

test("embedded file name stays editable after toggling its inline preview twice", async () => {
    patchWithCleanup(HtmlField.prototype, {
        getConfig() {
            const config = super.getConfig();
            config.Plugins = [
                ...config.Plugins.filter((P) => P !== FilePlugin),
                EmbeddedFilePlugin,
            ];
            return config;
        },
    });
    const fileProps = {
        fileData: { id: 1, name: "file.txt", filename: "file.txt", mimetype: "text/plain" },
    };
    Partner._records = [
        {
            id: 1,
            txt: `<p>first</p><div data-embedded="file" data-embedded-props='${JSON.stringify(
                fileProps
            )}'></div><p>last</p>`,
        },
    ];
    await mountView({
        type: "form",
        resId: 1,
        resModel: "partner",
        arch: `
            <form>
                <field name="txt" widget="html" options="{'embedded_components': True}"/>
            </form>`,
    });
    await waitFor('[data-embedded="file"] .o_file_name:contains("file.txt")');
    setSelectionInHtmlField("p:first-child");

    await click('[data-embedded="file"] .file-options-button');
    await animationFrame();
    await click(".file-inline-preview-button");
    await animationFrame();
    expect('[data-embedded="file"] iframe.o_file_preview_iframe').toHaveCount(1);
    // The file box is replaced by the preview: the menu is in an overlay.
    await hover('[data-embedded="file"]');
    await animationFrame();
    await click(".file-overlay .file-options-button");
    await animationFrame();
    await click(".file-inline-preview-button");
    await animationFrame();
    expect('[data-embedded="file"] iframe.o_file_preview_iframe').toHaveCount(0);

    // The preview was toggled from the overlay, outside of the editable, so
    // the field still has to commit that change. That commit restores the
    // editable selection: it must not happen once the name input is focused,
    // or it would blur it.
    await click('[data-embedded="file"] .o_file_name_container');
    await animationFrame();
    expect('[data-embedded="file"] input').toBeVisible();
    expect('[data-embedded="file"] input').toBeFocused();
});
