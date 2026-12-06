import { base64Img, setupEditor } from "@html_editor/../tests/_helpers/editor";
import { cleanLinkArtifacts } from "@html_editor/../tests/_helpers/format";
import { getContent, setContent, setSelection } from "@html_editor/../tests/_helpers/selection";
import { insertText } from "@html_editor/../tests/_helpers/user_actions";
import { HtmlField } from "@html_editor/fields/html_field";
import {
    click as mailClick,
    mailModels,
    openFormView,
    start,
} from "@mail/../tests/mail_test_helpers";
import {
    animationFrame,
    click,
    expect,
    press,
    queryOne,
    test,
    waitFor,
    waitForNone,
} from "@odoo/hoot";
import { contains, onRpc, serverState } from "@web/../tests/web_test_helpers";
import { location } from "@web/core/browser/browser";
import { patch } from "@web/core/utils/patch";
import {
    defineWebsiteModels,
    setupWebsiteBuilder,
} from "@website/../tests/builder/website_helpers";

defineWebsiteModels();

test("autocomplete should shown and able to edit the link", async () => {
    onRpc("/website/get_suggested_links", () => {
        expect.step("/website/get_suggested_links");
        return {
            matching_pages: [
                {
                    value: "/contactus",
                    label: "/contactus (Contact Us)",
                },
            ],
            others: [
                {
                    title: "Apps url",
                    values: [
                        {
                            value: "/contactus",
                            icon: "/website/static/description/icon.png",
                            label: "/contactus (Contact Us)",
                        },
                    ],
                },
            ],
        };
    });
    onRpc("/contactus", () => ({}));
    onRpc("/html_editor/link_preview_internal", () => ({}));

    const { el } = await setupEditor('<p>this is a <a href="http://test.com/">li[]nk</a></p>');

    await waitFor(".o-we-linkpopover");
    await click(".o_we_edit_link");
    await animationFrame();
    // the url input should be autocomplete
    await contains(".o-autocomplete--input").focus();

    // autocomplete dropdown should be there
    await press(["ctrl", "a"]);
    await press("c");
    // Should update preview with typed URL.
    expect(cleanLinkArtifacts(getContent(el))).toBe('<p>this is a <a href="c">link</a></p>');
    await waitFor(".o-autocomplete--dropdown-menu", { timeout: 3000 });
    expect.verifySteps(["/website/get_suggested_links"]);

    expect(".ui-autocomplete-category").toHaveCount(1);
    expect(".o-autocomplete--dropdown-item img").toHaveCount(1);

    await click(".o-autocomplete--dropdown-item:first");
    // Should update preview with selected item.
    expect(cleanLinkArtifacts(getContent(el))).toBe(
        '<p>this is a <a href="/contactus">link</a></p>'
    );
    await click(".o_we_apply_link");
    // the url should be applied after selecting a dropdown item
    expect(cleanLinkArtifacts(getContent(el))).toBe(
        '<p>this is a <a href="/contactus">li[]nk</a></p>'
    );

    await waitFor(".o_we_edit_link");
    await click(".o_we_edit_link");
    await animationFrame();
    await contains(".o-autocomplete--input").focus();

    await press(["ctrl", "a"]);
    await press("#");
    await waitFor(".o-autocomplete--dropdown-menu", { timeout: 3000 });
    // check the default page anchors are in the autocomplete dropdown
    expect(".o-autocomplete--dropdown-item:first").toHaveText("#top");
    expect(".o-autocomplete--dropdown-item:last").toHaveText("#bottom");
});

test("autocomplete suggestions for image links don’t update preview until applied", async () => {
    onRpc("/website/get_suggested_links", () => {
        expect.step("/website/get_suggested_links");
        return {
            matching_pages: [
                {
                    value: "/contactus",
                    label: "/contactus (Contact Us)",
                },
            ],
            others: [
                {
                    title: "Apps url",
                    values: [
                        {
                            value: "/contactus",
                            icon: "/website/static/description/icon.png",
                            label: "/contactus (Contact Us)",
                        },
                    ],
                },
            ],
        };
    });
    onRpc("/contactus", () => ({}));
    onRpc("/html_editor/link_preview_internal", () => ({}));

    const { el } = await setupEditor(
        `<p><a href="http://test.test/">[<img src="${base64Img}">]</a></p>`
    );

    await waitFor(".o-we-linkpopover");
    await click(".o_we_edit_link");
    await animationFrame();
    // the url input should be autocomplete
    await contains(".o-autocomplete--input").focus();

    // autocomplete dropdown should be there
    await press(["ctrl", "a"]);
    await press("c");
    // typing URL shouldn’t change image link preview.
    expect(getContent(el)).toBe(`<p><a href="http://test.test/"><img src="${base64Img}"></a></p>`);
    await waitFor(".o-autocomplete--dropdown-menu", { timeout: 3000 });
    expect.verifySteps(["/website/get_suggested_links"]);

    expect(".ui-autocomplete-category").toHaveCount(1);
    expect(".o-autocomplete--dropdown-item img").toHaveCount(1);

    await click(".o-autocomplete--dropdown-item:first");
    // selecting suggestion shouldn’t change image link preview.
    expect(getContent(el)).toBe(`<p><a href="http://test.test/"><img src="${base64Img}"></a></p>`);
    await click(".o_we_apply_link");
    // the url should be applied after selecting a dropdown item
    expect(getContent(el)).toBe(`<p><a href="/contactus">[<img src="${base64Img}">]</a></p>`);
});

test("LinkPopover opens in full composer", async () => {
    let htmlEditor;
    mailModels.MailComposeMessage._views = {
        "form,false": `
        <form js_class="mail_composer_form">
            <field name="body" type="html" widget="html_composer_message"/>
        </form>`,
    };
    patch(HtmlField.prototype, {
        onEditorLoad(editor) {
            htmlEditor = editor;
            return super.onEditorLoad(...arguments);
        },
    });
    await start();
    await openFormView("res.partner", serverState.partnerId);
    await mailClick("button", { text: "Log note" });
    await mailClick("button[title='Open Full Composer']");
    await waitFor(".modal .odoo-editor-editable");
    htmlEditor.editable.focus();
    await insertText(htmlEditor, "test");
    const node = queryOne(".modal .odoo-editor-editable div");
    setSelection({ anchorNode: node, anchorOffset: 0, focusNode: node, focusOffset: 1 });
    await mailClick(".o-we-toolbar [data-icon='link']");
    await waitFor(".o-we-linkpopover");
    await animationFrame();
    expect(".o-we-linkpopover").toHaveCount(1);
});

test("link redirection should be prefixed for url of website pages only", async () => {
    patch(window, {
        open(url) {
            expect.step("website page url prefixed");
            expect(url.pathname.startsWith("/@")).toBe(true);
        },
    });
    onRpc("/html_editor/link_preview_internal", () => ({}));
    onRpc("/contactus", () => ({}));
    onRpc("/odoo/project/1", () => ({}));
    onRpc("/web/project/1", () => ({}));

    // website pages should be prefixed with /@
    const { el } = await setupEditor('<p>this is a <a href="/contactus">li[]nk</a></p>');
    await waitFor(".o-we-linkpopover");
    await click(".o-we-linkpopover a");
    expect.verifySteps(["website page url prefixed"]);

    // other backend urls and external urls should not be prefixed
    setContent(el, `<p>this is a[] <a href="/odoo/project/1">link</a></p>`);
    await waitForNone(".o-we-linkpopover");
    setContent(el, `<p>this is a <a href="/odoo/project/1">li[]nk</a></p>`);
    await waitFor(".o-we-linkpopover");
    await click(".o-we-linkpopover a");
    expect.verifySteps([]);

    setContent(el, `<p>this is a[] <a href="/web/project/1">link</a></p>`);
    await waitForNone(".o-we-linkpopover");
    setContent(el, `<p>this is a <a href="/web/project/1">li[]nk</a></p>`);
    await waitFor(".o-we-linkpopover");
    await click(".o-we-linkpopover a");
    expect.verifySteps([]);

    setContent(el, `<p>this is a[] <a href="http://test.test">link</a></p>`);
    await waitForNone(".o-we-linkpopover");
    setContent(el, `<p>this is a <a href="http://test.test">li[]nk</a></p>`);
    await waitFor(".o-we-linkpopover");
    await click(".o-we-linkpopover a");
    expect.verifySteps([]);
});

test("link redirection should not be prefixed when the current page is not a website page", async () => {
    patch(window, {
        open(url) {
            expect.step("website page url prefixed");
            expect(url.pathname.startsWith("/@")).toBe(true);
        },
    });
    patch(location, {
        // simulating being on a non-website page (eg. backend) by using /odoo/ URL
        href: location.origin + "/odoo/contactus",
        hostname: location.hostname,
    });
    onRpc("/html_editor/link_preview_internal", () => ({}));
    onRpc("/contactus", () => ({}));

    // website pages should not be prefixed with /@
    await setupEditor('<p>this is a <a href="/contactus">li[]nk</a></p>');
    await waitFor(".o-we-linkpopover");
    await click(".o-we-linkpopover a");
    // the open method should not be called from onClickForcePreviewMode
    expect.verifySteps([]);
});

test("Focus should be on label when adding a new URL", async () => {
    const { editor } = await setupEditor("<p>ab[]</p>");
    await insertText(editor, "/link");
    await animationFrame();
    expect(".active .o-we-command-name").toHaveText("Link");
    await click(".o-we-command-name:first");
    await animationFrame();
    expect(".o-we-linkpopover").toHaveCount(1);
    expect(".o-we-linkpopover input.o_we_label_link").toBeFocused({
        message: "should focus label input by default",
    });
});

test("should open seo advanced popup when gear icon is clicked", async () => {
    await setupWebsiteBuilder(`
        <div id="wrapwrap">
            <p>this is a <a href="http://test.com/">link</a></p>
        </div>
    `);
    const linkText = queryOne(":iframe #wrapwrap a");
    setSelection({
        anchorNode: linkText.firstChild,
        anchorOffset: 1,
    });
    await waitFor(".o-we-linkpopover");
    await contains(".o_we_edit_link").click();
    await waitFor(".o_we_href_input_link");
    await contains(".o_we_href_input_link").click();
    await contains(".o-we-linkpopover [data-icon='settings']").click();
    expect(".o_sliding_panel").toHaveCount(1);
    expect(".o_sliding_panel .o-checkbox").toHaveCount(4);
});

test("should add rel='nofollow' when checkbox is selected and applied", async () => {
    await setupWebsiteBuilder(`
        <div id="wrapwrap">
            <p>this is a <a href="http://test.com/">link</a></p>
        </div>
    `);
    const linkText = queryOne(":iframe #wrapwrap a");
    setSelection({
        anchorNode: linkText.firstChild,
        anchorOffset: 1,
    });
    await waitFor(".o-we-linkpopover");
    await contains(".o_we_edit_link").click();
    await waitFor(".o_we_href_input_link");
    await contains(".o_we_href_input_link").click();
    await contains(".o-we-linkpopover [data-icon='settings']").click();
    expect(".o_sliding_panel").toHaveCount(1);
    await contains(".o_advance_options_grid > div:nth-of-type(1) input[type='checkbox']").click();
    await contains(".o_sliding_panel [data-icon='keyboard_arrow_left']").click();
    await waitFor(".o-we-linkpopover");
    await contains(".o_we_apply_link").click();
    expect(linkText).toHaveAttribute("rel", "nofollow");
});

test("should add multipule relAttribute in anchor tag when checkbox is selected and applied", async () => {
    await setupWebsiteBuilder(`
        <div id="wrapwrap">
            <p>this is a <a href="http://test.com/">link</a></p>
        </div>
    `);
    const linkText = queryOne(":iframe #wrapwrap a");
    setSelection({
        anchorNode: linkText.firstChild,
        anchorOffset: 1,
    });
    await waitFor(".o-we-linkpopover");
    await contains(".o_we_edit_link").click();
    await waitFor(".o_we_href_input_link");
    await contains(".o_we_href_input_link").click();
    await contains(".o-we-linkpopover [data-icon='settings']").click();
    expect(".o_sliding_panel").toHaveCount(1);
    await contains(".o_advance_options_grid > div:nth-of-type(1) input[type='checkbox']").click();
    await contains(".o_advance_options_grid > div:nth-of-type(2) input[type='checkbox']").click();
    await contains(".o_advance_options_grid > div:nth-of-type(3) input[type='checkbox']").click();
    await contains(".o_sliding_panel [data-icon='keyboard_arrow_left']").click();
    await waitFor(".o-we-linkpopover");
    await contains(".o_we_apply_link").click();
    expect(linkText).toHaveAttribute("rel", "nofollow noreferrer sponsored");
});

test("should add _blank attribute on open in a new window is checked", async () => {
    await setupWebsiteBuilder(`
        <div id="wrapwrap">
            <p>this is a <a href="http://test.com/">link</a></p>
        </div>
    `);
    const linkText = queryOne(":iframe #wrapwrap a");
    setSelection({
        anchorNode: linkText.firstChild,
        anchorOffset: 1,
    });
    await waitFor(".o-we-linkpopover");
    await contains(".o_we_edit_link").click();
    await waitFor(".o_we_href_input_link");
    await contains(".o_we_href_input_link").click();
    await contains(".o-we-linkpopover [data-icon='settings']").click();
    expect(".o_sliding_panel").toHaveCount(1);
    await contains(".o_advance_options_grid > div:nth-of-type(4) input[type='checkbox']").click();
    await contains(".o_advance_options_grid > div:nth-of-type(5) input[type='checkbox']").click();
    await click(".o_sliding_panel [data-icon='keyboard_arrow_left']");
    await waitFor(".o-we-linkpopover");
    await contains(".o_we_apply_link").click();
    expect(linkText).toHaveAttribute("target", "_blank");
    expect(linkText).toHaveAttribute("rel", "noopener");
});

test("should add, edit and remove URL parameters", async () => {
    await setupWebsiteBuilder(
        `<div id="wrapwrap"><a href="http://test.com/?e=1#top">link</a></div>`
    );
    const linkEl = queryOne(":iframe #wrapwrap a");
    setSelection({
        anchorNode: linkEl.firstChild,
        anchorOffset: 1,
    });
    await waitFor(".o-we-linkpopover");
    await contains(".o_we_edit_link").click();
    await waitFor(".o_we_href_input_link");
    await contains(".o-we-linkpopover [data-icon='settings']").click();

    const cardContentSelector = ".o_sliding_panel_content";
    expect(`${cardContentSelector} div:first-child input`).toHaveValue("e");
    await contains(`${cardContentSelector} + [data-icon='delete']`).click();
    expect(cardContentSelector).toHaveCount(0);

    for (const [name, value] of [
        ["b", "2"],
        ["r", "/x?y=1"],
        ["d", "${a.c}&d=#e"],
    ]) {
        await contains(".o_sliding_panel_add_btn").click();
        await contains(`${cardContentSelector}:last div:first-child input`).edit(name);
        await contains(`${cardContentSelector}:last div:last-child input`).edit(value);
    }
    await click(".o_sliding_panel [data-icon='keyboard_arrow_left']");
    await waitFor(".o-we-linkpopover");
    await contains(".o-we-linkpopover [data-icon='settings']").click();
    expect(`${cardContentSelector}:last div:last-child input`).toHaveValue("${a.c}&d=#e");
    await click(".o_sliding_panel [data-icon='keyboard_arrow_left']");
    await waitFor(".o-we-linkpopover");
    await contains(".o_we_apply_link").click();
    expect(linkEl).toHaveAttribute(
        "href",
        "http://test.com/?b=2&r=%2Fx%3Fy%3D1&d=%24%7Ba.c%7D%26d%3D%23e#top"
    );
});

test("adding a URL parameter to an anchor-only link should not leave an empty fragment", async () => {
    await setupWebsiteBuilder(`<div id="wrapwrap"><a href="#">link</a></div>`);
    const linkEl = queryOne(":iframe #wrapwrap a");
    setSelection({
        anchorNode: linkEl.firstChild,
        anchorOffset: 1,
    });
    await waitFor(".o-we-linkpopover");
    await contains(".o_we_edit_link").click();
    await waitFor(".o_we_href_input_link");
    await contains(".o-we-linkpopover [data-icon='settings']").click();
    expect(".o_sliding_panel_add_btn").toHaveCount(1);
    expect(".o_sliding_panel_content").toHaveCount(0);

    await contains(".o_sliding_panel_add_btn").click();
    await contains(".o_sliding_panel_content div:first-child input").edit("b");
    await contains(".o_sliding_panel_content div:last-child input").edit("2");
    await click(".o_sliding_panel [data-icon='keyboard_arrow_left']");
    await waitFor(".o-we-linkpopover");
    await contains(".o_we_apply_link").click();
    expect(linkEl).toHaveAttribute("href", "?b=2");
});

test("should allow target _blank on custom button", async () => {
    const { getEditor } = await setupWebsiteBuilder(`
        <div id="wrapwrap">
            <p>Hello</p>
        </div>
    `);
    const editor = getEditor();
    const linkText = editor.editable.querySelector("p");
    setSelection({
        anchorNode: linkText.firstChild,
        anchorOffset: 0,
        focusOffset: 5,
    });
    await waitFor(".o-we-toolbar");
    await click(".o-we-toolbar [data-icon='link']");
    await waitFor(".o_we_href_input_link");
    await contains(".o_we_href_input_link").click();
    await contains(".o-we-linkpopover input.o_we_href_input_link").edit("http://test.test/", {
        confirm: false,
    });
    await contains(".o-we-linkpopover [data-icon='settings']").click();
    expect(".o_sliding_panel").toHaveCount(1);
    await contains(".o_advance_options_grid > div:nth-of-type(4) input[type='checkbox']").click();
    await click(".o_sliding_panel [data-icon='keyboard_arrow_left']");
    await waitFor(".o-we-linkpopover");
    await contains(".o_we_apply_link").click();
    const anchor = editor.editable.querySelector("a");
    expect(anchor).toHaveAttribute("target", "_blank");
});
