import { describe, expect, test } from "@odoo/hoot";
import { setupEditor, testEditor } from "../_helpers/editor";
import {
    cleanTextNode,
    cleanTrailingBR,
    fillEmpty,
    removeInvisibleWhitespace,
    makeContentsInline,
    splitTextNode,
} from "@html_editor/utils/dom";
import { getContent } from "../_helpers/selection";
import { parseHTML } from "@html_editor/utils/html";
import { unformat } from "../_helpers/format";
import { queryOne } from "@odoo/hoot-dom";
import { QWebPlugin } from "@html_editor/others/qweb_plugin";

describe("splitAroundUntil", () => {
    test("should split a slice of text from its inline ancestry (1)", async () => {
        const { editor, el } = await setupEditor(
            `<p>a<span class="a">b<span class="b">cde</span>f</span>g</p>`
        );
        const [p] = el.childNodes;
        const cde = p.childNodes[1].childNodes[1].firstChild;
        // We want to test with "cde" being three separate text nodes.
        splitTextNode(cde, 2);
        const cd = cde.previousSibling;
        splitTextNode(cd, 1);
        const d = cd;
        const result = editor.shared.split.splitAroundUntil(d, p.childNodes[1]);
        expect(result).toHaveClass("a");
        expect(p.outerHTML).toBe(
            `<p>a<span class="a">b<span class="b">c</span></span><span class="a"><span class="b">d</span></span><span class="a"><span class="b">e</span>f</span>g</p>`
        );
    });

    test("should split a slice of text from its inline ancestry (2)", async () => {
        const { editor, el } = await setupEditor(
            `<p>a<span class="a">b<span class="b">cdefg</span>h</span>i</p>`
        );
        const [p] = el.childNodes;
        const cdefg = p.childNodes[1].childNodes[1].firstChild;
        // We want to test with "cdefg" being five separate text nodes.
        splitTextNode(cdefg, 4);
        const cdef = cdefg.previousSibling;
        splitTextNode(cdef, 3);
        const cde = cdef.previousSibling;
        splitTextNode(cde, 2);
        const cd = cde.previousSibling;
        splitTextNode(cd, 1);
        const d = cd;
        const result = editor.shared.split.splitAroundUntil(
            [d, d.nextSibling.nextSibling],
            p.childNodes[1]
        );
        expect(result).toHaveClass("a");
        expect(p.outerHTML).toBe(
            `<p>a<span class="a">b<span class="b">c</span></span><span class="a"><span class="b">def</span></span><span class="a"><span class="b">g</span>h</span>i</p>`
        );
    });

    test("should split from a textNode that has no siblings", async () => {
        const { editor, el } = await setupEditor(
            `<p>a<span class="a">b<span class="b">cde</span>f</span>g</p>`
        );
        const [p] = el.childNodes;
        const spanA = p.querySelector("span.a");
        const cde = p.querySelector("span.b").firstChild;
        const result = editor.shared.split.splitAroundUntil(cde, spanA);
        expect(result).toHaveClass("a");
        expect(result).not.toBe(spanA);
        expect(p.outerHTML).toBe(
            `<p>a<span class="a">b</span><span class="a"><span class="b">cde</span></span><span class="a">f</span>g</p>`
        );
    });

    test("should not do anything (nothing to split)", async () => {
        const { editor, el } = await setupEditor(
            `<p>a<span class="a"><span class="b">bcd</span></span>e</p>`
        );
        const [p] = el.childNodes;
        const bcd = p.querySelector("span.b").firstChild;
        const result = editor.shared.split.splitAroundUntil(bcd, p.childNodes[1]);
        expect(result).toBe(p.childNodes[1]);
        expect(p.outerHTML).toBe(`<p>a<span class="a"><span class="b">bcd</span></span>e</p>`);
    });

    test("should split when node is first child of inline ancestry (1)", async () => {
        const { editor, el } = await setupEditor(
            `<p>a<span class="a">b<span class="b">cde</span>f</span>g</p>`
        );
        const [p] = el.childNodes;
        const cde = p.childNodes[1].childNodes[1].firstChild;
        splitTextNode(cde, 2);
        const cd = cde.previousSibling;
        const result = editor.shared.split.splitAroundUntil(cd, p.childNodes[1]);
        expect(result).toHaveClass("a");
        expect(p.outerHTML).toBe(
            `<p>a<span class="a">b</span><span class="a"><span class="b">cd</span></span><span class="a"><span class="b">e</span>f</span>g</p>`
        );
    });

    test("should split when node is first child of inline ancestry (2)", async () => {
        const { editor, el } = await setupEditor(
            `<p>a<span class="a"><span class="b">bcd</span></span>e</p>`
        );
        const [p] = el.childNodes;
        const bcd = p.childNodes[1].childNodes[0].firstChild;
        splitTextNode(bcd, 2);
        const bc = bcd.previousSibling;
        const result = editor.shared.split.splitAroundUntil(bc, p.childNodes[1]);
        expect(result).toHaveClass("a");
        expect(p.outerHTML).toBe(
            `<p>a<span class="a"><span class="b">bc</span></span><span class="a"><span class="b">d</span></span>e</p>`
        );
    });

    test("should split when node is first child of inline ancestry (3)", async () => {
        const { editor, el } = await setupEditor(
            `<p>a<span class="a">b<span class="b">cde</span></span>f</p>`
        );
        const [p] = el.childNodes;
        const cde = p.childNodes[1].childNodes[1].firstChild;
        splitTextNode(cde, 2);
        const cd = cde.previousSibling;
        const result = editor.shared.split.splitAroundUntil(cd, p.childNodes[1]);
        expect(result).toHaveClass("a");
        expect(p.outerHTML).toBe(
            `<p>a<span class="a">b</span><span class="a"><span class="b">cd</span></span><span class="a"><span class="b">e</span></span>f</p>`
        );
    });

    test("should split when node is last child of inline ancestry (1)", async () => {
        const { editor, el } = await setupEditor(
            `<p>a<span class="a">b<span class="b">cde</span>f</span>g</p>`
        );
        const [p] = el.childNodes;
        const cde = p.childNodes[1].childNodes[1].firstChild;
        splitTextNode(cde, 2);
        const result = editor.shared.split.splitAroundUntil(cde, p.childNodes[1]);
        expect(result).toHaveClass("a");
        expect(p.outerHTML).toBe(
            `<p>a<span class="a">b<span class="b">cd</span></span><span class="a"><span class="b">e</span></span><span class="a">f</span>g</p>`
        );
    });

    test("should split when node is last child of inline ancestry (2)", async () => {
        const { editor, el } = await setupEditor(
            `<p>a<span class="a"><span class="b">bcd</span></span>e</p>`
        );
        const [p] = el.childNodes;
        const bcd = p.childNodes[1].childNodes[0].firstChild;
        splitTextNode(bcd, 2);
        const result = editor.shared.split.splitAroundUntil(bcd, p.childNodes[1]);
        expect(result).toHaveClass("a");
        expect(p.outerHTML).toBe(
            `<p>a<span class="a"><span class="b">bc</span></span><span class="a"><span class="b">d</span></span>e</p>`
        );
    });

    test("should split when node is last child of inline ancestry (3)", async () => {
        const { editor, el } = await setupEditor(
            `<p>a<span class="a"><span class="b">bcd</span>e</span>f</p>`
        );
        const [p] = el.childNodes;
        const bcd = p.childNodes[1].childNodes[0].firstChild;
        splitTextNode(bcd, 2);
        const result = editor.shared.split.splitAroundUntil(bcd, p.childNodes[1]);
        expect(result).toHaveClass("a");
        expect(p.outerHTML).toBe(
            `<p>a<span class="a"><span class="b">bc</span></span><span class="a"><span class="b">d</span></span><span class="a">e</span>f</p>`
        );
    });

    test("should split a multi-node inline range near end of ancestry", async () => {
        const { editor, el } = await setupEditor(
            `<p>a<span>b<strong>cde</strong>fgh<u>ijk</u>l</span>m</p>`
        );
        const [p] = el.childNodes;
        const cde = queryOne("strong").firstChild;
        const ijk = queryOne("u").firstChild;
        const result = editor.shared.split.splitAroundUntil([cde, ijk], p.childNodes[1]);
        expect(result.tagName).toBe("SPAN");
        expect(p.outerHTML).toBe(
            "<p>a<span>b</span><span><strong>cde</strong>fgh<u>ijk</u></span><span>l</span>m</p>"
        );
    });
});

describe("cleanTextNode", () => {
    test("should remove ZWS before cursor and preserve it", async () => {
        const { editor, el } = await setupEditor("<p>\u200B[]text</p>");
        const cursors = editor.shared.selection.preserveSelection();
        cleanTextNode(el.querySelector("p").firstChild, "\u200B", cursors);
        cursors.restore();
        expect(getContent(el)).toBe("<p>[]text</p>");
    });
    test("should remove ZWS before cursor and preserve it (2)", async () => {
        const { editor, el } = await setupEditor("<p>\u200Bt[]ext</p>");
        const cursors = editor.shared.selection.preserveSelection();
        cleanTextNode(el.querySelector("p").firstChild, "\u200B", cursors);
        cursors.restore();
        expect(getContent(el)).toBe("<p>t[]ext</p>");
    });
    test("should remove ZWS after cursor and preserve it", async () => {
        const { editor, el } = await setupEditor("<p>text[]\u200B</p>");
        const cursors = editor.shared.selection.preserveSelection();
        cleanTextNode(el.querySelector("p").firstChild, "\u200B", cursors);
        cursors.restore();
        expect(getContent(el)).toBe("<p>text[]</p>");
    });
    test("should remove ZWS after cursor and preserve it (2)", async () => {
        const { editor, el } = await setupEditor("<p>t[]ext\u200B</p>");
        const cursors = editor.shared.selection.preserveSelection();
        cleanTextNode(el.querySelector("p").firstChild, "\u200B", cursors);
        cursors.restore();
        expect(getContent(el)).toBe("<p>t[]ext</p>");
    });
    test("should remove multiple ZWS preserving cursor", async () => {
        const { editor, el } = await setupEditor("<p>\u200Bt\u200Be[]\u200Bxt\u200B</p>");
        const cursors = editor.shared.selection.preserveSelection();
        cleanTextNode(el.querySelector("p").firstChild, "\u200B", cursors);
        cursors.restore();
        expect(getContent(el)).toBe("<p>te[]xt</p>");
    });
    test("should remove multiple ZWNBSP preserving cursor", async () => {
        const { editor, el } = await setupEditor("<p>\uFEFFt\uFEFFe[]\uFEFFxt\uFEFF</p>");
        const cursors = editor.shared.selection.preserveSelection();
        cleanTextNode(el.querySelector("p").firstChild, "\uFEFF", cursors);
        cursors.restore();
        expect(getContent(el)).toBe("<p>te[]xt</p>");
    });
});

describe("makeContentsInline", () => {
    test("should unwrap P", async () => {
        const container = document.createElement("fake-container");
        container.innerHTML = "<p>text</p>";
        makeContentsInline(container);
        expect(container.innerHTML).toBe("text");
    });
    test("should unwrap DIV", async () => {
        const container = document.createElement("fake-container");
        container.innerHTML = "<div>text</div>";
        makeContentsInline(container);
        expect(container.innerHTML).toBe("text");
    });
    test("should unwrap P in DIV", async () => {
        const container = document.createElement("fake-container");
        container.innerHTML = "<div><p>text</p></div>";
        makeContentsInline(container);
        expect(container.innerHTML).toBe("text");
    });
    test("should not unwrap inline", async () => {
        const container = document.createElement("fake-container");
        container.innerHTML = "<strong>text</strong>";
        makeContentsInline(container);
        expect(container.innerHTML).toBe("<strong>text</strong>");
    });
    test("should unwrap multiple Ps and insert BR between", async () => {
        const container = document.createElement("fake-container");
        container.innerHTML = "<p>text1</p><p>text2</p>";
        makeContentsInline(container);
        expect(container.innerHTML).toBe("text1<br>text2");
    });
    test("should unwrap multiple Ps in multiple DIVs and insert BR between", async () => {
        const container = document.createElement("fake-container");
        container.innerHTML =
            "<div><p>text1</p><p>text2</p><div><div><p>text3</p><p>text4</p><div>";
        makeContentsInline(container);
        expect(container.innerHTML).toBe("text1<br>text2<br>text3<br>text4");
    });
    test("should preserve inline elements when unwrapping P", async () => {
        const container = document.createElement("fake-container");
        container.innerHTML = "<p><strong>text1</strong><u>text2</u></p>";
        makeContentsInline(container);
        expect(container.innerHTML).toBe("<strong>text1</strong><u>text2</u>");
    });
    test("should preserve inline elements when unwrapping P in DIV", async () => {
        const container = document.createElement("fake-container");
        container.innerHTML = "<div><p><strong>text1</strong><u>text2</u></p><div>";
        makeContentsInline(container);
        expect(container.innerHTML).toBe("<strong>text1</strong><u>text2</u>");
    });
});

describe("cleanTrailingBR", () => {
    test("should remove the trailing BR of a block", async () => {
        const { el } = await setupEditor("<p>abc<br></p>");
        cleanTrailingBR(el.querySelector("p"));
        expect(el.innerHTML).toBe("<p>abc</p>");
    });
    test("should keep the BR of an empty block", async () => {
        const { el } = await setupEditor("<p><br></p>");
        cleanTrailingBR(el.querySelector("p"));
        expect(el.innerHTML).toBe("<p><br></p>");
    });
    test("should keep the second BR of a double trailing BR", async () => {
        const { el } = await setupEditor("<p>abc<br><br></p>");
        cleanTrailingBR(el.querySelector("p"));
        expect(el.innerHTML).toBe("<p>abc<br><br></p>");
    });
    test("should keep the BR at the end of an inline followed by text", async () => {
        const { el } = await setupEditor("<p><strong>abc<br></strong>def<br></p>");
        cleanTrailingBR(el.querySelector("strong"));
        expect(el.innerHTML).toBe("<p><strong>abc<br></strong>def<br></p>");
    });
    test("should remove the BR at the end of an inline ending its block", async () => {
        const { el } = await setupEditor("<p><strong>abc<br></strong></p>");
        cleanTrailingBR(el.querySelector("strong"));
        expect(el.innerHTML).toBe("<p><strong>abc</strong></p>");
    });
});

describe("wrapInlinesInBlocks", () => {
    test("should wrap text node in P", async () => {
        const { editor } = await setupEditor("");
        const div = document.createElement("div");
        div.innerHTML = "text";
        editor.shared.dom.wrapInlinesInBlocks(div);
        expect(div.innerHTML).toBe("<p>text</p>");
    });
    test("should wrap inline element in P", async () => {
        const { editor } = await setupEditor("");
        const div = document.createElement("div");
        div.innerHTML = "<strong>text</strong>";
        editor.shared.dom.wrapInlinesInBlocks(div);
        expect(div.innerHTML).toBe("<p><strong>text</strong></p>");
    });
    test("should not do anything to block element", async () => {
        const { editor } = await setupEditor("");
        const div = document.createElement("div");
        div.innerHTML = "<p>text</p>";
        editor.shared.dom.wrapInlinesInBlocks(div);
        expect(div.innerHTML).toBe("<p>text</p>");
    });
    test("should wrap inlines in P", async () => {
        const { editor } = await setupEditor("");
        const div = document.createElement("div");
        div.innerHTML = "textnode<strong>inline</strong><p>p</p>";
        editor.shared.dom.wrapInlinesInBlocks(div);
        expect(div.innerHTML).toBe("<p>textnode<strong>inline</strong></p><p>p</p>");
    });
    test("should wrap inlines in P (2)", async () => {
        const { editor } = await setupEditor("");
        const div = document.createElement("div");
        div.innerHTML = "<strong>inline</strong><p>p</p>textnode";
        editor.shared.dom.wrapInlinesInBlocks(div);
        expect(div.innerHTML).toBe("<p><strong>inline</strong></p><p>p</p><p>textnode</p>");
    });
    test("should turn a BR into a paragraph break", async () => {
        const { editor } = await setupEditor("");
        const div = document.createElement("div");
        div.innerHTML = "abc<br>def";
        editor.shared.dom.wrapInlinesInBlocks(div);
        expect(div.innerHTML).toBe("<p>abc</p><p>def</p>");
    });
    test("should remove a BR that has no effect", async () => {
        const { editor } = await setupEditor("");
        const div = document.createElement("div");
        div.innerHTML = "abc<br>def<br>";
        editor.shared.dom.wrapInlinesInBlocks(div);
        expect(div.innerHTML).toBe("<p>abc</p><p>def</p>");
    });
    test("empty lines should become empty paragraphs", async () => {
        const { editor } = await setupEditor("");
        const div = document.createElement("div");
        div.innerHTML = "abc<br><br>def";
        editor.shared.dom.wrapInlinesInBlocks(div);
        expect(div.innerHTML).toBe("<p>abc</p><p><br></p><p>def</p>");
    });
    test("empty lines should become empty paragraphs (2)", async () => {
        const { editor } = await setupEditor("");
        const div = document.createElement("div");
        div.innerHTML = "<br>";
        editor.shared.dom.wrapInlinesInBlocks(div);
        expect(div.innerHTML).toBe("<p><br></p>");
    });
    test("empty lines should become empty paragraphs (3)", async () => {
        const { editor } = await setupEditor("");
        const div = document.createElement("div");
        div.innerHTML = "<br>abc";
        editor.shared.dom.wrapInlinesInBlocks(div);
        expect(div.innerHTML).toBe("<p><br></p><p>abc</p>");
    });
    test("mix: handle blocks, inlines and BRs", async () => {
        const { editor } = await setupEditor("");
        const div = document.createElement("div");
        div.innerHTML = "a<br><strong>b</strong><h1>c</h1><br>d<h2>e</h2><br>";
        editor.shared.dom.wrapInlinesInBlocks(div);
        expect(div.innerHTML).toBe(
            "<p>a</p><p><strong>b</strong></p><h1>c</h1><p><br></p><p>d</p><h2>e</h2><p><br></p>"
        );
    });
    test("wrap block with display style inline in div", async () => {
        // Second part should be wrapped automatically when the editor starts
        const { el, editor } = await setupEditor(
            `<div><br></div><div contenteditable="false" style="display: inline;">inline</div>`
        );
        const div = el.querySelector("div");
        editor.shared.selection.setSelection({ anchorNode: div, anchorOffset: 0 });
        editor.shared.selection.focusEditable();
        // dom insert should take care not to insert inline content at the root
        // inline non-phrasing content should not be added in a paragraph-related
        // element.
        editor.shared.dom.insert(
            parseHTML(
                editor.document,
                `<div contenteditable="false" style="display: inline;">inline</div>`
            )
        );
        editor.shared.history.commit();
        // It is debatable whether an empty paragraph-related element
        // should be kept or not after inserting an inline flow-content element
        // (which would be wrapped inside a div, not in the paragraph-related
        // element).
        expect(getContent(el)).toBe(
            unformat(`
                <p data-selection-placeholder=""><br></p>
                <div>
                    <div contenteditable="false" style="display: inline;">inline</div>[]
                </div>
                <p data-selection-placeholder=""><br></p>
                <div>
                    <div contenteditable="false" style="display: inline;">inline</div>
                </div>
                <p data-selection-placeholder=""><br></p>
            `)
        );
    });
    test("wrap a mix of inline elements in div", async () => {
        // Second part should be wrapped automatically when the editor starts
        const { el, editor } = await setupEditor(
            `<div><br></div>text<div contenteditable="false" style="display: inline;">inline</div><span class="a">span</span>`
        );
        const div = el.querySelector("div");
        editor.shared.selection.setSelection({ anchorNode: div, anchorOffset: 0 });
        editor.shared.selection.focusEditable();
        // dom insert should take care not to insert inline content at the root
        // inline non-phrasing content should not be added in a paragraph-related
        // element.
        editor.shared.dom.insert(
            parseHTML(
                editor.document,
                `text<div contenteditable="false" style="display: inline;">inline</div><span class="a">span</span>`
            )
        );
        editor.shared.history.commit();
        expect(getContent(el)).toBe(
            unformat(`
                <div class="o-paragraph">text</div>
                <div>
                    <div contenteditable="false" style="display: inline;">inline</div><span class="a">span[]</span>
                </div>
                <p data-selection-placeholder=""><br></p>
                <div>
                    text
                    <div contenteditable="false" style="display: inline;">inline</div>
                    <span class="a">span</span>
                </div>
                <p data-selection-placeholder=""><br></p>
            `)
        );
    });
    test("wrap a mix of inline elements in div with br", async () => {
        // Second part should be wrapped automatically when the editor starts
        const { el, editor } = await setupEditor(
            `<div>[]<br></div>text<br><div contenteditable="false" style="display: inline;">inline</div><br><span class="a">span</span>`
        );
        const div = el.querySelector("div");
        editor.shared.selection.setSelection({ anchorNode: div, anchorOffset: 0 });
        // dom insert should take care not to insert inline content at the root
        // inline non-phrasing content should not be added in a paragraph-related
        // element.
        editor.shared.dom.insert(
            parseHTML(
                editor.document,
                `text<br><div contenteditable="false" style="display: inline;">inline</div><br><span class="a">span</span>`
            )
        );
        editor.shared.history.commit();
        expect(getContent(el)).toBe(
            unformat(`
                <div class="o-paragraph">text</div>
                <div>
                    <div contenteditable="false" style="display: inline;">inline</div>
                </div>
                <p>
                    <span class="a">span[]</span>
                </p>
                <div class="o-paragraph">text</div>
                <div>
                    <div contenteditable="false" style="display: inline;">inline</div>
                </div>
                <div class="o-paragraph">
                    <span class="a">span</span>
                </div>
            `)
        );
    });
    test("should wrap inlines in P, preserving space", async () => {
        const { editor } = await setupEditor("");
        const div = document.createElement("div");
        div.innerHTML = "<span>abc</span> <span>def</span>";
        editor.shared.dom.wrapInlinesInBlocks(div);
        expect(div.innerHTML).toBe("<p><span>abc</span> <span>def</span></p>");
    });
    test("should not remove invisible unremovable nodes", async () => {
        const { editor } = await setupEditor("");
        const div = document.createElement("div");
        div.innerHTML = 'text<span class="oe_unremovable"></span>more';
        editor.shared.dom.wrapInlinesInBlocks(div);
        expect(div.innerHTML).toBe('<p>text<span class="oe_unremovable"></span>more</p>');
    });
    test("should remove invisible removable nodes", async () => {
        const { editor } = await setupEditor("");
        const div = document.createElement("div");
        div.innerHTML = "text<span></span>more";
        editor.shared.dom.wrapInlinesInBlocks(div);
        expect(div.innerHTML).toBe("<p>textmore</p>");
    });
    test("should keep t-set descendants of removed invisible nodes", async () => {
        const { editor } = await setupEditor("", { config: { includePlugins: [QWebPlugin] } });
        const div = document.createElement("div");
        div.innerHTML = 'text<span><t t-set="x" t-value="1"></t></span>more';
        editor.shared.dom.wrapInlinesInBlocks(div);
        expect(div.innerHTML).toBe('<div>text<t t-set="x" t-value="1"></t>more</div>');
    });
});

describe("fillEmpty", () => {
    test("should not add fill a shrunk protected block, nor add a ZWS to it", async () => {
        const { el } = await setupEditor('<div data-oe-protected="true"></div>');
        expect(el.innerHTML).toBe(
            '<p data-selection-placeholder=""><br></p><div data-oe-protected="true" contenteditable="false"></div><p data-selection-placeholder=""><br></p>'
        );
        const div = el.firstChild;
        fillEmpty(div);
        expect(el.innerHTML).toBe(
            '<p data-selection-placeholder=""><br></p><div data-oe-protected="true" contenteditable="false"></div><p data-selection-placeholder=""><br></p>'
        );
    });
    test("should not fill a block containing a canvas", async () => {
        const { el } = await setupEditor("<div><canvas></canvas></div>");
        expect(el.innerHTML).toBe('<div class="o-paragraph"><canvas></canvas></div>');
        const div = el.firstChild;
        fillEmpty(div);
        expect(el.innerHTML).toBe('<div class="o-paragraph"><canvas></canvas></div>');
    });
});

describe("removeInvisibleWhitespace", () => {
    test("should remove invisible whitespace from an element and preserve the selection", async () => {
        await testEditor({
            contentBefore: `<p>
                <u>
                    abc
                </u>
                def
                <span>
                    <b>
                        ghi
                    </b>
                    jkl
                </span>
                mno
                <i>
                    pqr
                </i>
            </p>`,
            stepFunction: (editor) => {
                const cursors = editor.shared.selection.preserveSelection();
                removeInvisibleWhitespace(editor.editable.querySelector("p"), cursors);
                cursors.restore();
            },
            contentAfter: `<p><u>abc</u> def<span><b> ghi</b> jkl</span> mno<i> pqr</i></p>`,
        });
    });
});

describe("crash fixes", () => {
    test("inserting a br should not crash", async () => {
        const { el, editor } = await setupEditor("<p>a[]</p>");
        const br = document.createElement("br");
        editor.shared.dom.insert(br);
        expect(getContent(el)).toBe("<p>a[]</p>");
    });
});
