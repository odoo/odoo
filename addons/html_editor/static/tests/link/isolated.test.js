import { click, describe, expect, test } from "@odoo/hoot";
import { deleteBackward, insertText, simulateArrowKeyPress } from "../_helpers/user_actions";
import { setupEditor, testEditor } from "../_helpers/editor";
import { descendants } from "@html_editor/utils/dom_traversal";
import { tick } from "@odoo/hoot-mock";
import { getContent, moveSelectionOutsideEditor, setSelection } from "../_helpers/selection";
import { cleanLinkArtifacts } from "../_helpers/format";
import { animationFrame, pointerDown, pointerUp, press } from "@odoo/hoot-dom";
import { expectElementCount } from "../_helpers/ui_expectations";
import { isBlock } from "@html_editor/utils/blocks";
import { onRpc, patchWithCleanup } from "@web/../tests/web_test_helpers";
import { QWebPlugin } from "@html_editor/others/qweb_plugin";

test("should pad a link with ZWNBSPs and add visual indication", async () => {
    await testEditor({
        contentBefore: '<p>a<a href="http://test.test/">b</a>c</p>',
        contentBeforeEdit: '<p>a\ufeff<a href="http://test.test/">\ufeffb\ufeff</a>\ufeffc</p>',
        stepFunction: async (editor) => {
            setSelection({ anchorNode: editor.editable.querySelector("a"), anchorOffset: 1 });
            await tick();
        },
        contentAfterEdit:
            '<p>a\ufeff<a href="http://test.test/" class="o_link_in_selection">\ufeff[]b\ufeff</a>\ufeffc</p>',
        contentAfter: '<p>a<a href="http://test.test/">[]b</a>c</p>',
    });
});

test("should pad a link with ZWNBSPs and add visual indication (2)", async () => {
    await testEditor({
        contentBefore: '<p>a<a href="http://test.test/"><span class="a">b</span></a></p>',
        contentBeforeEdit:
            '<p>a\ufeff<a href="http://test.test/"><span class="a">\ufeffb\ufeff</span></a>\ufeff</p>',
        stepFunction: async (editor) => {
            setSelection({ anchorNode: editor.editable.querySelector("a span"), anchorOffset: 0 });
            await tick();
        },
        contentAfterEdit:
            '<p>a\ufeff<a href="http://test.test/" class="o_link_in_selection"><span class="a">[]\ufeffb\ufeff</span></a>\ufeff</p>',
        contentAfter: '<p>a<a href="http://test.test/"><span class="a">[]b</span></a></p>',
    });
});

test("should use ZWNBSPS rather than selection placeholders around a link", async () => {
    await testEditor({
        contentBefore: '<div contenteditable="true"><a>xyz</a></div>',
        stepFunction: (editor) => {
            const anchor = editor.editable.querySelector("a");
            // These are the conditions that make links special with regards to
            // selection placeholders. They are included here so that, should
            // they change, we can review the test.
            expect(editor.shared.split.isUnsplittable(anchor)).toBe(true);
            expect(isBlock(anchor)).toBe(false);
        },
        contentAfterEdit:
            '<div contenteditable="true" class="o-paragraph">\ufeff<a>\ufeffxyz\ufeff</a>\ufeff</div>',
    });
});

test("should pad a link with ZWNBSPs inside the formats of its label", async () => {
    await testEditor({
        contentBefore: '<p>a<a href="#/"><s><u>b</u></s></a>c</p>',
        contentBeforeEdit: '<p>a\ufeff<a href="#/"><s><u>\ufeffb\ufeff</u></s></a>\ufeffc</p>',
    });
});

test("should pad a link with ZWNBSPs inside the formats at the edges of its label", async () => {
    await testEditor({
        contentBefore: '<p>a<a href="#/"><s>b</s>c<u>d</u></a>e</p>',
        contentBeforeEdit: '<p>a\ufeff<a href="#/"><s>\ufeffb</s>c<u>d\ufeff</u></a>\ufeffe</p>',
    });
});

test("should not pad a link with ZWNBSPs inside a QWeb directive", async () => {
    await testEditor({
        config: { includePlugins: [QWebPlugin] },
        contentBefore: '<p><a href="#/"><t t-if="x">b</t></a></p>',
        contentBeforeEdit:
            '<p>\ufeff<a href="#/">\ufeff<t t-if="x" data-oe-t-inline="true" data-oe-t-group="0" data-oe-t-group-active="true">b</t>\ufeff</a>\ufeff</p>',
    });
});

test("should not pad a link with ZWNBSPs inside an empty inline", async () => {
    await testEditor({
        contentBefore:
            '<p>a<a href="http://test.test/">bc<strong data-oe-zws-empty-inline="">\u200b[]</strong></a>d</p>',
        contentBeforeEdit:
            '<p>a\ufeff<a href="http://test.test/" class="o_link_in_selection">\ufeffbc<strong data-oe-zws-empty-inline="">\u200b[]</strong>\ufeff</a>\ufeffd</p>',
    });
});

test("should pad a link ending with a line break", async () => {
    await testEditor({
        contentBefore: '<p><a href="#/">b<br>c<br></a>d</p>',
        contentBeforeEdit: '<p>\ufeff<a href="#/">\ufeffb<br>c<br>\ufeff</a>\ufeffd</p>',
    });
});

test("should keep the format when typing at the start of a formatted link", async () => {
    const { editor, el } = await setupEditor(
        '<p>a<a href="http://test.test/"><s>b[]c</s></a>d</p>'
    );
    await simulateArrowKeyPress(editor, "ArrowLeft");
    await insertText(editor, "x");
    expect(getContent(el)).toBe(
        '<p>a\ufeff<a href="http://test.test/" class="o_link_in_selection"><s>\ufeffx[]bc\ufeff</s></a>\ufeffd</p>'
    );
});

test("should keep a formatted link padded with ZWNBSPs when retyping its label", async () => {
    const { editor, el } = await setupEditor(
        '<p>a<a href="http://test.test/"><s>[bc]</s></a>d</p>'
    );
    deleteBackward(editor);
    await insertText(editor, "xy");
    expect(getContent(el)).toBe(
        '<p>a\ufeff<a href="http://test.test/" class="o_link_in_selection"><s>\ufeffxy[]\ufeff</s></a>\ufeffd</p>'
    );
});

test("should remove the emptied format of a link on save", async () => {
    await testEditor({
        contentBefore: '<p>a<a href="http://test.test/"><s>[bc]</s>de</a>f</p><p>g</p>',
        stepFunction: async (editor) => {
            deleteBackward(editor);
            setSelection({ anchorNode: editor.editable.lastChild.firstChild, anchorOffset: 0 });
            await tick();
        },
        contentAfterEdit:
            '<p>a\ufeff<a href="http://test.test/">\ufeff<s data-oe-zws-empty-inline="">\u200b</s>de\ufeff</a>\ufefff</p><p>[]g</p>',
        contentAfter: '<p>a<a href="http://test.test/">de</a>f</p><p>[]g</p>',
    });
});

test("should keep link padded with ZWNBSPs after a delete", async () => {
    await testEditor({
        contentBefore: '<p>a<a href="http://test.test/">b[]</a>c</p>',
        stepFunction: deleteBackward,
        contentAfterEdit:
            '<p>a\ufeff<a href="http://test.test/" class="o_link_in_selection">\ufeff[]\ufeff</a>\ufeffc</p>',
        contentAfter: "<p>a[]c</p>",
    });
});

test("should keep isolated link after a delete and typing", async () => {
    await testEditor({
        contentBefore: '<p>a<a href="http://test.test/">b[]</a>c</p>',
        stepFunction: async (editor) => {
            deleteBackward(editor);
            await insertText(editor, "a");
            await insertText(editor, "b");
            await insertText(editor, "c");
        },
        contentAfter: '<p>a<a href="http://test.test/">abc[]</a>c</p>',
    });
});

test("should delete the content from the link when popover is active", async () => {
    const { editor, el } = await setupEditor('<p><a href="http://test.test/">abc[]abc</a></p>');
    await expectElementCount(".o-we-linkpopover", 1);
    deleteBackward(editor);
    deleteBackward(editor);
    deleteBackward(editor);
    const content = getContent(el);
    expect(content).toBe(
        '<p>\ufeff<a href="http://test.test/" class="o_link_in_selection">\ufeff[]abc\ufeff</a>\ufeff</p>'
    );
    expect(cleanLinkArtifacts(content)).toBe('<p><a href="http://test.test/">[]abc</a></p>');
});

describe("should zwnbsp-pad simple text link", () => {
    const removeZwnbsp = (editor) => {
        for (const descendant of descendants(editor.editable)) {
            if (descendant.nodeType === Node.TEXT_NODE && descendant.textContent === "\ufeff") {
                descendant.remove();
            }
        }
    };
    test("should zwnbsp-pad simple text link (1)", async () => {
        await testEditor({
            contentBefore: '<p>a[]<a href="#/">bc</a>d</p>',
            contentBeforeEdit: '<p>a[]\ufeff<a href="#/">\ufeffbc\ufeff</a>\ufeffd</p>',
            stepFunction: async (editor) => {
                removeZwnbsp(editor);
                const p = editor.editable.querySelector("p");
                // set the selection via the parent
                setSelection({ anchorNode: p, anchorOffset: 1 });
                // insert the zwnbsp again
                editor.shared.dom.normalize();
            },
            contentAfterEdit: '<p>a[]\ufeff<a href="#/">\ufeffbc\ufeff</a>\ufeffd</p>',
        });
    });
    test("should zwnbsp-pad simple text link (2)", async () => {
        await testEditor({
            contentBefore: '<p>a<a href="http://test.test/">[]bc</a>d</p>',
            contentBeforeEdit:
                '<p>a\ufeff<a href="http://test.test/" class="o_link_in_selection">\ufeff[]bc\ufeff</a>\ufeffd</p>',
            stepFunction: async (editor) => {
                removeZwnbsp(editor);
                const a = editor.editable.querySelector("a");
                // set the selection via the parent
                setSelection({ anchorNode: a, anchorOffset: 0 });
                await tick();
                // insert the zwnbsp again
                editor.shared.dom.normalize();
            },
            contentAfterEdit:
                '<p>a\ufeff<a href="http://test.test/" class="o_link_in_selection">\ufeff[]bc\ufeff</a>\ufeffd</p>',
        });
    });
    test("should zwnbsp-pad simple text link (3)", async () => {
        await testEditor({
            contentBefore: '<p>a<a href="http://test.test/">b[]</a>d</p>',
            contentBeforeEdit:
                '<p>a\ufeff<a href="http://test.test/" class="o_link_in_selection">\ufeffb[]\ufeff</a>\ufeffd</p>',
            stepFunction: async (editor) => {
                const a = editor.editable.querySelector("a");
                // Insert an extra character as a text node so we can set
                // the selection between the characters while still
                // targetting their parent.
                a.appendChild(editor.document.createTextNode("c"));
                removeZwnbsp(editor);
                // set the selection via the parent
                setSelection({ anchorNode: a, anchorOffset: 1 });
                await tick();
                // insert the zwnbsp again
                editor.shared.dom.normalize();
            },
            contentAfterEdit:
                '<p>a\ufeff<a href="http://test.test/" class="o_link_in_selection">\ufeffb[]c\ufeff</a>\ufeffd</p>',
        });
    });
    test("should zwnbsp-pad simple text link (4)", async () => {
        await testEditor({
            contentBefore: '<p>a<a href="http://test.test/">bc[]</a>d</p>',
            contentBeforeEdit:
                '<p>a\ufeff<a href="http://test.test/" class="o_link_in_selection">\ufeffbc[]\ufeff</a>\ufeffd</p>',
            stepFunction: async (editor) => {
                removeZwnbsp(editor);
                const a = editor.editable.querySelector("a");
                // set the selection via the parent
                setSelection({ anchorNode: a, anchorOffset: 1 });
                await tick();
                // insert the zwnbsp again
                editor.shared.dom.normalize();
            },
            contentAfterEdit:
                '<p>a\ufeff<a href="http://test.test/" class="o_link_in_selection">\ufeffbc[]\ufeff</a>\ufeffd</p>',
        });
    });
    test("should zwnbsp-pad simple text link (5)", async () => {
        await testEditor({
            contentBefore: '<p>a<a href="#/">bc</a>[]d</p>',
            contentBeforeEdit: '<p>a\ufeff<a href="#/">\ufeffbc\ufeff</a>\ufeff[]d</p>',
            stepFunction: async (editor) => {
                removeZwnbsp(editor);
                const p = editor.editable.querySelector("p");
                // set the selection via the parent
                setSelection({ anchorNode: p, anchorOffset: 2 });
                await tick();
                // insert the zwnbsp again
                editor.shared.dom.normalize();
            },
            contentAfterEdit: '<p>a\ufeff<a href="#/">\ufeffbc\ufeff</a>\ufeff[]d</p>',
        });
    });
});

test("should not zwnbsp-pad display block link", async () => {
    await testEditor({
        contentBefore: '<p>a<a href="http://test.test/" style="display: block;">[]b</a>c</p>',
        contentBeforeEdit: '<p>a<a href="http://test.test/" style="display: block;">[]b</a>c</p>',
    });
});

test("should zwnbsp-pad inline nav-link", async () => {
    await testEditor({
        contentBefore:
            '<p>a<a href="http://test.test/" class="nav-link" style="display: inline;">[]b</a>c</p>',
        contentBeforeEdit:
            '<p>a\ufeff<a href="http://test.test/" class="nav-link o_link_in_selection" style="display: inline;">\ufeff[]b\ufeff</a>\ufeffc</p>',
    });
});

test("should not zwnbsp-pad link with block fontawesome", async () => {
    await testEditor({
        contentBefore:
            '<p>a<a href="http://test.test/">[]<i style="display: flex;" class="oi oi-filled" data-icon="star"></i></a>b</p>',
        contentBeforeEdit:
            '<p>a<a href="http://test.test/">\ufeff[]<i style="display: flex;" class="oi oi-filled" data-icon="star" contenteditable="false">\u200b</i>\ufeff</a>b</p>',
    });
});

test("should not zwnbsp-pad link with image", async () => {
    await testEditor({
        contentBefore: '<p>a<a href="http://test.test/">[]<img style="display: inline;"></a>b</p>',
        contentBeforeEdit:
            '<p>a<a href="http://test.test/">[]<img style="display: inline;"></a>b</p>',
    });
});

test("should remove zwnbsp from middle of the link", async () => {
    await testEditor({
        contentBefore: '<p><a href="#/">content</a></p>',
        contentBeforeEdit:
            // The editable selection is in the link (first leaf of the editable
            // upon initialization).
            '<p>\ufeff<a href="#/">\ufeffcontent\ufeff</a>\ufeff</p>',
        stepFunction: async (editor) => {
            // Cursor before the FEFF text node
            setSelection({ anchorNode: editor.editable.querySelector("a"), anchorOffset: 0 });
            await insertText(editor, "more ");
        },
        contentAfterEdit:
            '<p>\ufeff<a href="#/" class="o_link_in_selection">\ufeffmore []content\ufeff</a>\ufeff</p>',
        contentAfter: '<p><a href="#/">more []content</a></p>',
    });
});

test("should remove zwnbsp from middle of the link (2)", async () => {
    await testEditor({
        contentBefore: '<p><a href="#/">content</a></p>',
        contentBeforeEdit:
            // The editable selection is in the link (first leaf of the editable
            // upon initialization).
            '<p>\ufeff<a href="#/">\ufeffcontent\ufeff</a>\ufeff</p>',
        stepFunction: async (editor) => {
            // Cursor inside the FEFF text node
            setSelection({
                anchorNode: editor.editable.querySelector("a").firstChild,
                anchorOffset: 0,
            });
            await insertText(editor, "more ");
        },
        contentAfterEdit:
            '<p>\ufeff<a href="#/" class="o_link_in_selection">\ufeffmore []content\ufeff</a>\ufeff</p>',
        contentAfter: '<p><a href="#/">more []content</a></p>',
    });
});

describe("button", () => {
    test("should zwnbps-pad links with .btn class", async () => {
        await testEditor({
            contentBefore: '<p><a href="#" class="btn">content</a></p>',
            contentBeforeEdit: '<p>\ufeff<a href="#" class="btn">\ufeffcontent\ufeff</a>\ufeff</p>',
        });
    });

    test("should type inside button after backspacing into it", async () => {
        const { editor, el } = await setupEditor(
            '<p>before<a class="btn" href="http://test.test/">in</a>x[]after</p>'
        );
        expect(getContent(el)).toBe(
            '<p>before\ufeff<a class="btn" href="http://test.test/">\ufeffin\ufeff</a>\ufeffx[]after</p>'
        );
        deleteBackward(editor);
        expect(getContent(el)).toBe(
            '<p>before\ufeff<a class="btn" href="http://test.test/">\ufeffin\ufeff</a>\ufeff[]after</p>'
        );
        deleteBackward(editor);
        await animationFrame();
        expect(getContent(el)).toBe(
            '<p>before\ufeff<a class="btn o_link_in_selection" href="http://test.test/">\ufeffin[]\ufeff</a>\ufeffafter</p>'
        );
        await insertText(editor, "side");
        expect(getContent(el)).toBe(
            '<p>before\ufeff<a class="btn o_link_in_selection" href="http://test.test/">\ufeffinside[]\ufeff</a>\ufeffafter</p>'
        );
    });

    test("should type inside a formatted button after backspacing into it", async () => {
        const { editor, el } = await setupEditor(
            '<p>before<a class="btn" href="http://test.test/"><s>in</s></a>x[]after</p>'
        );
        deleteBackward(editor);
        deleteBackward(editor);
        await animationFrame();
        await insertText(editor, "side");
        expect(getContent(el)).toBe(
            '<p>before\ufeff<a class="btn o_link_in_selection" href="http://test.test/"><s>\ufeffinside[]\ufeff</s></a>\ufeffafter</p>'
        );
    });

    test("should delete previous character without errors when backspacing with the cursor in between a zwnbsp and the left edge of a button", async () => {
        const { editor, el } = await setupEditor(
            '<p>before[]<a class="btn" href="#/">in</a>after</p>'
        );
        const p = el.querySelector("p");
        setSelection({ anchorNode: p, anchorOffset: 2 });
        await tick();
        expect(getContent(el)).toBe(
            '<p>before\ufeff[]<a class="btn" href="#/">\ufeffin\ufeff</a>\ufeffafter</p>'
        );
        deleteBackward(editor);
        expect(getContent(el)).toBe(
            '<p>befor[]\ufeff<a class="btn" href="#/">\ufeffin\ufeff</a>\ufeffafter</p>'
        );
    });
});

test("Should not highlight link if editable not focused", async () => {
    const { el } = await setupEditor('<p><a href="http://test.test/">abc</a></p>');
    expect(getContent(el)).toBe(
        '<p>\ufeff<a href="http://test.test/">\ufeffabc\ufeff</a>\ufeff</p>'
    );
});

test("Should highlight link if editable focused", async () => {
    const { el } = await setupEditor('<p><a href="http://test.test/">abc</a></p>');
    el.focus();
    setSelection({ anchorNode: el.querySelector("a"), anchorOffset: 0 });
    await animationFrame();
    expect(getContent(el)).toBe(
        '<p>\ufeff<a href="http://test.test/" class="o_link_in_selection">[]\ufeffabc\ufeff</a>\ufeff</p>'
    );
});

describe.tags("desktop");
describe("should position the cursor outside the link", () => {
    test("clicking at the end of block after a link", async () => {
        const { el } = await setupEditor('<p><a href="#/">test</a></p>');
        const a = el.querySelector("a");
        const rect = a.getBoundingClientRect();
        const clientX = rect.right + 1;
        const clientY = rect.top + rect.height / 2;
        patchWithCleanup(document, {
            caretPositionFromPoint: () => ({ offsetNode: a.firstChild.nextSibling, offset: 4 }),
        });
        await click(el, { clientX, clientY });
        await animationFrame();
        expect(getContent(el)).toBe('<p>\ufeff<a href="#/">\ufefftest\ufeff</a>\ufeff[]</p>');
    });

    test("clicking at the end of a link", async () => {
        const { el, editor } = await setupEditor('<p><a href="#/">test</a></p>');
        const a = el.querySelector("a");
        const rect = a.getBoundingClientRect();
        const clientX = rect.right - 1;
        const clientY = rect.top + rect.height / 2;
        patchWithCleanup(document, {
            caretPositionFromPoint: () => ({ offsetNode: a.firstChild.nextSibling, offset: 4 }),
        });
        let called = false;
        // We should let the browser set the selection for this case
        const original = editor.shared.selection.setSelection.bind(editor.shared.selection);
        editor.shared.selection.setSelection = (...args) => {
            called = true;
            original(...args);
        };
        await click(a, { clientX, clientY });
        await animationFrame();
        expect(called).toBe(false);
    });

    test("clicking at the end padding of the button", async () => {
        const { el, editor } = await setupEditor(
            '<p><a class="btn btn-primary" href="#/">test</a></p>'
        );
        const a = el.querySelector("a");
        const rect = a.getBoundingClientRect();
        const clientX = rect.right - 1;
        const clientY = rect.top + rect.height / 2;
        patchWithCleanup(document, {
            caretPositionFromPoint: () => ({ offsetNode: a.firstChild.nextSibling, offset: 4 }),
        });
        let called = false;
        // We should let the browser set the selection for this case
        const original = editor.shared.selection.setSelection.bind(editor.shared.selection);
        editor.shared.selection.setSelection = (...args) => {
            called = true;
            original(...args);
        };
        await click(a, { clientX, clientY });
        await animationFrame();
        expect(called).toBe(false);
    });

    test("clicking at the start padding of the button", async () => {
        onRpc("/test", () => ({}));
        onRpc("/html_editor/link_preview_internal", () => ({}));
        const { el } = await setupEditor('<p><a class="btn btn-primary" href="/test">test</a></p>');
        const a = el.querySelector("a");
        const rect = a.getBoundingClientRect();
        const clientX = rect.left + 1;
        const clientY = rect.top + rect.height / 2;
        patchWithCleanup(document, {
            caretPositionFromPoint: () => ({ offsetNode: a.firstChild, offset: 0 }),
        });
        await click(a, { clientX, clientY });
        await animationFrame();
        expect(getContent(el)).toBe(
            '<p>\ufeff<a class="btn btn-primary o_link_in_selection" href="/test">\ufeff[]test\ufeff</a>\ufeff</p>'
        );
    });

    test("clicking at the start padding of a formatted button", async () => {
        onRpc("/test", () => ({}));
        onRpc("/html_editor/link_preview_internal", () => ({}));
        const { el } = await setupEditor(
            '<p><a class="btn btn-primary" href="/test"><s>test</s></a></p>'
        );
        const a = el.querySelector("a");
        const rect = a.getBoundingClientRect();
        const clientX = rect.left + 1;
        const clientY = rect.top + rect.height / 2;
        patchWithCleanup(document, {
            // The click lands on the padding of the button, outside its label.
            elementFromPoint: () => a,
            caretPositionFromPoint: () => ({
                offsetNode: a.querySelector("s").firstChild,
                offset: 0,
            }),
        });
        await click(a, { clientX, clientY });
        await animationFrame();
        expect(getContent(el)).toBe(
            '<p>\ufeff<a class="btn btn-primary o_link_in_selection" href="/test"><s>\ufeff[]test\ufeff</s></a>\ufeff</p>'
        );
    });

    test("clicking at the end after the button", async () => {
        const { el } = await setupEditor('<p><a class="btn btn-primary" href="#/">test</a></p>');
        const a = el.querySelector("a");
        const rect = a.getBoundingClientRect();
        const clientX = rect.right + 1;
        const clientY = rect.top + rect.height / 2;
        patchWithCleanup(document, {
            caretPositionFromPoint: () => ({ offsetNode: a, offset: 3 }),
        });
        await click(a.parentElement, { clientX, clientY });
        await animationFrame();
        expect(getContent(el)).toBe(
            '<p>\ufeff<a class="btn btn-primary" href="#/">\ufefftest\ufeff</a>\ufeff[]</p>'
        );
    });
    test("clicking inside a formated link", async () => {
        const { el, editor } = await setupEditor(
            '<p><a href="/fake"><strong>link</strong></a></p>'
        );
        const strong = el.querySelector("strong");
        const rect = strong.getBoundingClientRect();
        const clientX = rect.right + 1;
        const clientY = rect.top + rect.height / 2;
        patchWithCleanup(document, {
            caretPositionFromPoint: () => ({ offsetNode: strong, offset: 2 }),
        });
        let called = false;
        // We should let the browser set the selection for this case
        const original = editor.shared.selection.setSelection.bind(editor.shared.selection);
        editor.shared.selection.setSelection = (...args) => {
            called = true;
            original(...args);
        };
        await click(strong, { clientX, clientY });
        await animationFrame();
        expect(called).toBe(false);
        // The selection is set by the browser, but since the unit test events are not trusted,
        // the selection is not actually set. So we just check that the content is unchanged.
        expect(getContent(el)).toBe(
            '<p>\ufeff<a href="/fake"><strong>\ufefflink\ufeff</strong></a>\ufeff</p>'
        );
    });
    test("clicking at the end of the button when editor is blur", async () => {
        onRpc("/html_editor/link_preview_internal", () => ({}));
        onRpc("/test", () => ({}));
        const { el } = await setupEditor(
            '<p><a class="btn btn-primary" href="/test">t[]est</a></p>'
        );
        const a = el.querySelector("a");
        const rect = a.getBoundingClientRect();
        const clientX = rect.right + 1;
        const clientY = rect.top + rect.height / 2;
        patchWithCleanup(document, {
            caretPositionFromPoint: () => ({ offsetNode: a, offset: 3 }),
        });
        moveSelectionOutsideEditor();
        await tick();
        await click(a.parentElement, { clientX, clientY });
        await animationFrame();
        expect(getContent(el)).toBe(
            '<p>\ufeff<a class="btn btn-primary" href="/test">\ufefftest\ufeff</a>\ufeff[]</p>'
        );
    });
    test("clicking at the start padding of the button when editor is blur", async () => {
        onRpc("/html_editor/link_preview_internal", () => ({}));
        onRpc("/test", () => ({}));
        const { el } = await setupEditor(
            '<p><a class="btn btn-primary" href="/test">t[]est</a></p>'
        );
        const a = el.querySelector("a");
        const rect = a.getBoundingClientRect();
        const clientX = rect.left + 1;
        const clientY = rect.top + rect.height / 2;
        patchWithCleanup(document, {
            caretPositionFromPoint: () => ({ offsetNode: a.firstChild, offset: 0 }),
        });
        moveSelectionOutsideEditor();
        await tick();
        await click(a, { clientX, clientY });
        await animationFrame();
        expect(getContent(el)).toBe(
            '<p>\ufeff<a class="btn btn-primary o_link_in_selection" href="/test">\ufeff[]test\ufeff</a>\ufeff</p>'
        );
    });
    describe("pressing at the end of block after a link", () => {
        const setupPointerDownAfterLink = async () => {
            const { el } = await setupEditor('<p><a href="#/">test</a></p>');
            const a = el.querySelector("a");
            const rect = a.getBoundingClientRect();
            const position = { clientX: rect.right + 1, clientY: rect.top + rect.height / 2 };
            patchWithCleanup(document, {
                caretPositionFromPoint: () => ({ offsetNode: a.firstChild.nextSibling, offset: 4 }),
            });
            el.focus();
            const events = await pointerDown(el, position);
            // The native drag selection must not be prevented
            expect(events.get("pointerdown").defaultPrevented).toBe(false);
            // Simulate the browser placing the caret inside the link while the
            // pointer is down, as it does during a drag selection.
            setSelection({ anchorNode: a.firstChild.nextSibling, anchorOffset: 4 });
            await animationFrame(); // selectionchange
            return { el, a, position };
        };

        test("should not highlight the link while dragging before reaching it", async () => {
            const { el, position } = await setupPointerDownAfterLink();
            expect(getContent(el)).toBe('<p>\ufeff<a href="#/">\ufefftest[]\ufeff</a>\ufeff</p>');
            await expectElementCount(".o-we-linkpopover", 0);

            await pointerUp(el, position);
            await animationFrame();
            expect(getContent(el)).toBe('<p>\ufeff<a href="#/">\ufefftest\ufeff</a>\ufeff[]</p>');
        });

        test("should keep the selection when dragging over the link", async () => {
            const { el, a, position } = await setupPointerDownAfterLink();
            setSelection({
                anchorNode: a.firstChild.nextSibling,
                anchorOffset: 4,
                focusNode: a.firstChild.nextSibling,
                focusOffset: 1,
            });
            await animationFrame(); // selectionchange
            expect(getContent(el)).toBe('<p>\ufeff<a href="#/">\ufefft]est[\ufeff</a>\ufeff</p>');

            await pointerUp(el, position);
            await animationFrame();
            expect(getContent(el)).toBe(
                '<p>\ufeff<a href="#/" class="o_link_in_selection">\ufefft]est[\ufeff</a>\ufeff</p>'
            );
        });
    });
    test("should not open the link popover until the pointer is released", async () => {
        onRpc("/test", () => ({}));
        onRpc("/html_editor/link_preview_internal", () => ({}));
        const { el } = await setupEditor('<p>abc <a href="/test">test</a> def</p>');
        const a = el.querySelector("a");
        el.focus();
        await pointerDown(a);
        // Simulate the browser placing the caret inside the link
        setSelection({ anchorNode: a.firstChild.nextSibling, anchorOffset: 2 });
        await animationFrame(); // selectionchange
        expect(getContent(el)).toBe(
            '<p>abc \ufeff<a href="/test">\ufeffte[]st\ufeff</a>\ufeff def</p>'
        );
        await expectElementCount(".o-we-linkpopover", 0);

        await pointerUp(a);
        await animationFrame();
        expect(getContent(el)).toBe(
            '<p>abc \ufeff<a href="/test" class="o_link_in_selection">\ufeffte[]st\ufeff</a>\ufeff def</p>'
        );
        await expectElementCount(".o-we-linkpopover", 1);
    });
});

test("Should properly properly delete characters at link edges (1)", async () => {
    const { el } = await setupEditor('<p>a<a href="http://test.test/">b[]</a>c</p>');
    await press(["Backspace"]);
    expect(getContent(el)).toBe(
        `<p>a\ufeff<a href="http://test.test/" class="o_link_in_selection">\ufeff[]\ufeff</a>\ufeffc</p>`
    );
    await press(["Backspace"]);
    expect(getContent(el)).toBe("<p>[]c</p>");
});

test("Should properly properly delete characters at link edges (2)", async () => {
    const { el } = await setupEditor('<p>a<a href="http://test.test/">[]b</a>c</p>');
    await press(["Delete"]);
    expect(getContent(el)).toBe(
        `<p>a\ufeff<a href="http://test.test/" class="o_link_in_selection">\ufeff[]\ufeff</a>\ufeffc</p>`
    );
    await press(["Delete"]);
    expect(getContent(el)).toBe("<p>a[]</p>");
});

test("Should properly properly delete characters at link edges (3)", async () => {
    const { el } = await setupEditor('<p>a<a href="http://test.test/">[]b</a>c</p>');
    await press(["Backspace"]);
    expect(getContent(el)).toBe(
        `<p>\ufeff<a href="http://test.test/" class="o_link_in_selection">\ufeff[]b\ufeff</a>\ufeffc</p>`
    );
});

test("Should properly properly delete characters at link edges (4)", async () => {
    const { el } = await setupEditor('<p>a<a href="http://test.test/">b[]</a>c</p>');
    await press(["Delete"]);
    expect(getContent(el)).toBe(
        `<p>a\ufeff<a href="http://test.test/" class="o_link_in_selection">\ufeffb[]\ufeff</a>\ufeff</p>`
    );
});
