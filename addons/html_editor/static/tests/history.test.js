import { Plugin } from "@html_editor/plugin";
import { parseHTML } from "@html_editor/utils/html";
import { describe, expect, test, freezeTime } from "@odoo/hoot";
import { click, pointerDown, pointerUp, press, queryOne, microTick } from "@odoo/hoot-dom";
import { animationFrame, mockUserAgent, tick } from "@odoo/hoot-mock";
import { setupEditor, testEditor } from "./_helpers/editor";
import { getContent, setSelection } from "./_helpers/selection";
import { expectElementCount } from "./_helpers/ui_expectations";
import {
    commit,
    deleteBackward,
    ensureDistinctHistoryCommit,
    insertText,
    redo,
    splitBlock,
    undo,
} from "./_helpers/user_actions";
import { execCommand } from "./_helpers/userCommands";
import { nodeToTree } from "@html_editor/core/dom_reference_map_plugin";
import { beforeAfterHistoryProperty, HISTORY_COMMIT_TYPES } from "@html_editor/core/history_plugin";
import { withSequence } from "@html_editor/utils/resource";
import { NATIVE_MUTATION_TYPES } from "../src/core/dom_observer_plugin";
import { patchWithCleanup } from "@web/../tests/web_test_helpers";

describe("reset", () => {
    test("should not add mutations in the current commit from the normalization when calling reset", async () => {
        const TestPlugin = class extends Plugin {
            static id = "test";
            resources = {
                normalize_processors: () => {
                    this.editable.firstChild.setAttribute("data-test-normalize", "1");
                    return this.editable;
                },
            };
        };
        const { el, plugins } = await setupEditor("<p>a</p>", {
            config: { includePlugins: [TestPlugin] },
        });
        const historyPlugin = plugins.get("history");
        expect(el.firstChild.getAttribute("data-test-normalize")).toBe("1");
        expect(historyPlugin.commits.length).toBe(1);
        const domObserverPlugin = plugins.get("domObserver");
        expect(domObserverPlugin.mutations.length).toBe(0);
    });

    test.tags("desktop");
    test("open table picker shouldn't add mutations", async () => {
        const { editor, el, plugins } = await setupEditor("<p>[]</p>");

        await insertText(editor, "/tab");
        await press("enter");
        await animationFrame();
        await expectElementCount(".o-we-tablepicker", 1);
        expect(getContent(el)).toBe(
            `<p o-we-hint-text='Type "/" for commands' class="o-we-hint">[]</p>`
        );
        const domObserverPlugin = plugins.get("domObserver");
        expect(domObserverPlugin.mutations.length).toBe(0);

        await click(".odoo-editor-editable p");
        await animationFrame();
        await expectElementCount(".o-we-tablepicker", 0);
        expect(domObserverPlugin.mutations.length).toBe(0);
    });
});

describe("undo", () => {
    test("should undo a backspace", async () => {
        await testEditor({
            contentBefore: "<p>ab []cd</p>",
            stepFunction: async (editor) => {
                deleteBackward(editor); // <p>ab[]cd</p>
                undo(editor); // <p>ab []cd</p>
            },
            contentAfter: "<p>ab []cd</p>",
        });
    });

    test("should undo a backspace, then do nothing on undo", async () => {
        await testEditor({
            contentBefore: "<p>ab []cd</p>",
            stepFunction: async (editor) => {
                deleteBackward(editor); // <p>ab[]cd</p>
                undo(editor); // <p>ab []cd</p>
                undo(editor); // <p>ab []cd</p> (nothing to undo)
            },
            contentAfter: "<p>ab []cd</p>",
        });
    });

    test("should discard draft mutations", async () => {
        const { el, editor } = await setupEditor(`<p>[]c</p>`);
        const p = el.querySelector("p");
        editor.shared.dom.insert("a");
        editor.shared.history.commit();
        p.prepend(document.createTextNode("b"));
        undo(editor);
        expect(getContent(el)).toBe(`<p>[]c</p>`);
        redo(editor);
        expect(getContent(el)).toBe(`<p>a[]c</p>`);
    });
});

describe("redo", () => {
    test("should undo, then redo a backspace", async () => {
        await testEditor({
            contentBefore: "<p>ab []cd</p>",
            stepFunction: async (editor) => {
                deleteBackward(editor); // <p>ab[]cd</p>
                undo(editor); // <p>ab []cd</p>
                redo(editor); // <p>ab[]cd</p>
            },
            contentAfter: "<p>ab[]cd</p>",
        });
    });

    test("should undo, then redo a backspace, then undo again to get back to the starting point", async () => {
        await testEditor({
            contentBefore: "<p>ab []cd</p>",
            stepFunction: async (editor) => {
                deleteBackward(editor); // <p>ab[]cd</p>
                undo(editor); // <p>ab []cd</p>
                redo(editor); // <p>ab[]cd</p>
                undo(editor); // <p>ab []cd</p>
            },
            contentAfter: "<p>ab []cd</p>",
        });
    });

    test("should undo, then redo a backspace, then do nothing on redo", async () => {
        await testEditor({
            contentBefore: "<p>ab []cd</p>",
            stepFunction: async (editor) => {
                deleteBackward(editor); // <p>ab[]cd</p>
                undo(editor); // <p>ab []cd</p>
                redo(editor); // <p>ab[]cd</p>
                redo(editor); // <p>ab[]cd</p> (nothing to redo)
            },
            contentAfter: "<p>ab[]cd</p>",
        });
    });

    test("should undo, then undo, then redo, then redo two backspaces, then do nothing on redo, then undo", async () => {
        await testEditor({
            contentBefore: "<p>ab []cd</p>",
            stepFunction: async (editor) => {
                deleteBackward(editor); // <p>ab[]cd</p>
                deleteBackward(editor); // <p>a[]cd</p>
                undo(editor); // <p>ab []cd</p> (grouped the two actions)
                undo(editor); // <p>ab []cd</p> (nothing to undo)
                redo(editor); // <p>a[]cd</p> (grouped the two actions)
                redo(editor); // <p>a[]cd</p> (nothing to redo)
                redo(editor); // <p>a[]cd</p> (nothing to redo)
            },
            contentAfter: "<p>a[]cd</p>",
        });
    });

    test("should 2x undo, then 2x redo, then 2x undo, then 2x redo a backspace", async () => {
        await testEditor({
            contentBefore: "<p>ab []cd</p>",
            stepFunction: async (editor) => {
                deleteBackward(editor); // <p>ab[]cd</p>
                undo(editor); // <p>ab []cd</p>
                undo(editor); // <p>ab []cd</p> (nothing to undo)
                redo(editor); // <p>ab[]cd</p>
                redo(editor); // <p>ab[]cd</p> (nothing to redo)
                undo(editor); // <p>ab []cd</p>
                undo(editor); // <p>ab []cd</p> (nothing to undo)
                redo(editor); // <p>ab[]cd</p>
                redo(editor); // <p>ab[]cd</p> (nothing to redo)
            },
            contentAfter: "<p>ab[]cd</p>",
        });
    });

    test("should type a, b, c, undo x2, d, undo x2, redo x2", async () => {
        await testEditor({
            contentBefore: "<p>[]</p>",
            stepFunction: async (editor) => {
                await insertText(editor, "a");
                await ensureDistinctHistoryCommit();
                await insertText(editor, "b");
                await ensureDistinctHistoryCommit();
                await insertText(editor, "c");
                await ensureDistinctHistoryCommit();
                undo(editor);
                undo(editor);
                await insertText(editor, "d");
                undo(editor);
                undo(editor);
                redo(editor);
                redo(editor);
            },
            contentAfter: "<p>ad[]</p>",
        });
    });

    test("should type a, b, c, undo x2, d, undo, redo x2", async () => {
        await testEditor({
            contentBefore: "<p>[]</p>",
            stepFunction: async (editor) => {
                await insertText(editor, "a");
                await ensureDistinctHistoryCommit();
                await insertText(editor, "b");
                await ensureDistinctHistoryCommit();
                await insertText(editor, "c");
                await ensureDistinctHistoryCommit();
                undo(editor);
                undo(editor);
                await insertText(editor, "d");
                undo(editor);
                redo(editor);
                redo(editor);
            },
            contentAfter: "<p>ad[]</p>",
        });
    });

    test("should type a, b, undo x2, redo, undo, redo x2", async () => {
        await testEditor({
            contentBefore: "<p>[]</p>",
            stepFunction: async (editor) => {
                await insertText(editor, "a");
                await insertText(editor, "b");
                undo(editor);
                undo(editor);
                redo(editor);
                undo(editor);
                redo(editor);
                redo(editor);
            },
            contentAfter: "<p>ab[]</p>",
        });
    });

    test("should discard draft mutations", async () => {
        const { el, editor } = await setupEditor(`<p>[]c</p>`);
        const p = el.querySelector("p");
        editor.shared.dom.insert("a");
        editor.shared.history.commit();
        undo(editor);
        expect(getContent(el)).toBe(`<p>[]c</p>`);
        p.prepend(document.createTextNode("b"));
        redo(editor);
        expect(getContent(el)).toBe(`<p>a[]c</p>`);
        undo(editor);
        expect(getContent(el)).toBe(`<p>[]c</p>`);
    });

    test("undo then redo, then re-undo, then re-redo and set the selection where we expect it", async () => {
        const { editor, el } = await setupEditor("<p>a</p><p>b</p>");
        const [p1, p2] = editor.editable.querySelectorAll("p");
        editor.shared.selection.setCursorEnd(p1);
        // DO
        await insertText(editor, "A");
        await ensureDistinctHistoryCommit();
        expect(getContent(el)).toBe("<p>aA[]</p><p>b</p>", { message: "insert A" });
        editor.shared.selection.setCursorEnd(p2);
        await insertText(editor, "B");
        await ensureDistinctHistoryCommit();
        expect(getContent(el)).toBe("<p>aA</p><p>bB[]</p>", { message: "insert B" });
        // UNDO
        await press(["ctrl", "z"]);
        expect(getContent(el)).toBe("<p>aA</p><p>b[]</p>", { message: "undo insert B" });
        await press(["ctrl", "z"]);
        expect(getContent(el)).toBe("<p>a[]</p><p>b</p>", { message: "undo insert A" });
        // REDO
        await press(["ctrl", "y"]);
        expect(getContent(el)).toBe("<p>aA[]</p><p>b</p>", { message: "redo insert A" });
        await press(["ctrl", "y"]);
        expect(getContent(el)).toBe("<p>aA</p><p>bB[]</p>", { message: "redo insert B" });
        // REUNDO
        await press(["ctrl", "z"]);
        expect(getContent(el)).toBe("<p>aA</p><p>b[]</p>", { message: "undo insert B" });
        await press(["ctrl", "z"]);
        expect(getContent(el)).toBe("<p>a[]</p><p>b</p>", { message: "undo insert A" });
        // REREDO
        await press(["ctrl", "y"]);
        expect(getContent(el)).toBe("<p>aA[]</p><p>b</p>", { message: "redo insert A" });
        await press(["ctrl", "y"]);
        expect(getContent(el)).toBe("<p>aA</p><p>bB[]</p>", { message: "redo insert B" });
    });

    test("redo should revert changes made while undoing", async () => {
        let p;
        const { el, editor } = await setupEditor("<p>[]a</p>", {
            config: {
                resources: {
                    on_revert_history_commit_handlers: (commit) => {
                        if (commit.type === HISTORY_COMMIT_TYPES.STANDARD) {
                            p.dataset.undone = "true";
                        }
                    },
                },
            },
        });
        p = el.querySelector("p");
        await insertText(editor, "b");

        undo(editor);
        expect(getContent(el)).toBe('<p data-undone="true">[]a</p>');

        redo(editor);
        expect(getContent(el)).toBe("<p>b[]a</p>");
    });
});

describe("selection", () => {
    test("should stage the selection upon click", async () => {
        const { editor, el } = await setupEditor("<p>a</p>");
        const pElement = queryOne("p");
        await pointerDown(pElement);
        setSelection({
            anchorNode: pElement.firstChild,
            anchorOffset: 0,
            focusNode: pElement.firstChild,
            focusOffset: 0,
        });
        await tick();
        await pointerUp(pElement);
        await tick();
        const nodeId = editor.shared.domReferenceMap.getNodeId(pElement.firstChild);
        expect(editor.shared.history.getStaged("selection")).toEqual({
            anchorNodeId: nodeId,
            anchorOffset: 0,
            focusNodeId: nodeId,
            focusOffset: 0,
        });
        expect(getContent(el)).toBe("<p>[]a</p>");
    });

    test("undo should restore the selection staged at startup and after each commit", async () => {
        const { editor, el } = await setupEditor("<p>a[]d</p>");
        const text = el.querySelector("p").firstChild;

        // Change 1: a[]d -> ab[]d
        text.textContent = "abd";
        setSelection({ anchorNode: text, anchorOffset: 2 });
        editor.shared.history.commit();

        // Change 2: ab[]d -> abc[]d
        text.textContent = "abcd";
        setSelection({ anchorNode: text, anchorOffset: 3 });
        editor.shared.history.commit();

        // Undo 1: abc[]d -> ab[]d
        editor.shared.history.undo();
        expect(getContent(el)).toBe("<p>ab[]d</p>");

        // Undo 2: ab[]d -> a[]d
        editor.shared.history.undo();
        expect(getContent(el)).toBe("<p>a[]d</p>");
    });
});

describe("commit", () => {
    test('should allow insertion of nested contenteditable="true"', async () => {
        await testEditor({
            contentBefore: `<div contenteditable="false"></div>`,
            stepFunction: async (editor) => {
                const editable = '<div contenteditable="true">abc</div>';
                editor.editable.querySelector("div").innerHTML = editable;
                editor.shared.history.commit();
            },
            contentAfter: `<div contenteditable="false"><div contenteditable="true">abc</div></div>`,
        });
    });
});

describe("system classes and attributes", () => {
    class TestSystemClassesPlugin extends Plugin {
        static id = "testRenderClasses";
        resources = {
            system_classes: ["x"],
            system_attributes: ["data-x"],
        };
    }
    test("should prevent system classes to be added", async () => {
        await testEditor({
            contentBefore: `<p>a</p>`,
            stepFunction: async (editor) => {
                const p = editor.editable.querySelector("p");
                p.className = "x";
                editor.shared.history.commit();
                const history = editor.plugins.find((p) => p.constructor.id === "history");
                expect(history.commits.length).toBe(1);
            },
            config: { includePlugins: [TestSystemClassesPlugin] },
        });
    });

    test("system classes are ignored by history (neither added or removed)", async () => {
        const { editor, el } = await setupEditor(`<p>a[]</p>`, {
            config: { includePlugins: [TestSystemClassesPlugin] },
        });
        const p = editor.editable.querySelector("p");
        p.className = "x y";
        commit(editor);
        undo(editor);
        expect(getContent(el)).toBe(`<p class="x">a[]</p>`);
        redo(editor);
        expect(getContent(el)).toBe(`<p class="x y">a[]</p>`);
    });

    test("system class with char mutation", async () => {
        await testEditor({
            contentBefore: `<p>a[]</p>`,
            stepFunction: async (editor) => {
                const p = editor.editable.querySelector("p");
                p.className = "x";
                p.textContent = "b";
                editor.shared.selection.setCursorEnd(p);
                commit(editor);
                undo(editor);
                redo(editor);
            },
            contentAfter: `<p class="x">b[]</p>`,
            config: { includePlugins: [TestSystemClassesPlugin] },
        });
    });

    test("system attributes mutations are ignored by history", async () => {
        const { editor, el } = await setupEditor(`<p>a[]</p>`, {
            config: { includePlugins: [TestSystemClassesPlugin] },
        });
        const p = editor.editable.querySelector("p");
        p.setAttribute("data-x", "1");
        p.setAttribute("data-y", "1");
        commit(editor);
        undo(editor);
        expect(getContent(el)).toBe(`<p data-x="1">a[]</p>`);
        redo(editor);
        expect(getContent(el)).toBe(`<p data-x="1" data-y="1">a[]</p>`);
    });

    test("should skip the mutations if no changes in state", async () => {
        const { el, plugins } = await setupEditor(`<p class="y">a</p>`, {
            config: { includePlugins: [TestSystemClassesPlugin] },
        });

        /** @type {import("../src/core/dom_observer_plugin").DomObserverPlugin"} */
        const domObserverPlugin = plugins.get("domObserver");
        const p = el.querySelector("p");
        p.className = "";
        p.className = "y";
        domObserverPlugin.stageMutations();
        domObserverPlugin.revertMutations(domObserverPlugin.mutations);

        expect(getContent(el)).toBe(`<p class="y">a</p>`);
    });

    test("should not copy system classes when changing a tag name", async () => {
        const { el, editor } = await setupEditor(`<p class="x">a[]</p>`, {
            config: { includePlugins: [TestSystemClassesPlugin] },
        });
        editor.shared.dom.setBlock({
            tagName: "h1",
        });
        expect(getContent(el)).toBe(`<h1>a[]</h1>`);
    });
});

describe("makeSavePoint", () => {
    test("makeSavePoint should correctly revert mutations (1)", async () => {
        const { el, editor } = await setupEditor(
            `<p>a[b<span style="color: tomato;">c</span>d]e</p>`
        );
        // The stageSelection should have been triggered by the click on
        // the editable. As we set the selection programmatically, we dispatch the
        // selection here for the commands that relies on it.
        // If the selection of the editor would be programatically set upon start
        // (like an autofocus feature), it would be the role of the autofocus
        // feature to trigger the stageSelection.
        editor.shared.selection.stageSelection();
        const restore = editor.shared.history.makeSavePoint();
        execCommand(editor, "formatBold");
        restore();
        expect(getContent(el)).toBe(`<p>a[b<span style="color: tomato;">c</span>d]e</p>`);
    });
    test("makeSavePoint keeps old draft mutations, discards new ones, and does not add an unnecessary commit", async () => {
        const { el, editor } = await setupEditor(`<p>[]c</p>`);
        expect(editor.shared.history.getCommits().length).toBe(1);
        const p = el.querySelector("p");
        // draft to save
        p.append(document.createTextNode("d"));
        expect(getContent(el)).toBe(`<p>[]cd</p>`);
        const savepoint = editor.shared.history.makeSavePoint();
        // draft to discard
        p.append(document.createTextNode("e"));
        expect(getContent(el)).toBe(`<p>[]cde</p>`);
        savepoint();
        expect(getContent(el)).toBe(`<p>[]cd</p>`);
        expect(editor.shared.history.getCommits().length).toBe(1);
    });
    test("applying a makeSavePoint reverses ulterior reversible commits and adds a new restore commit, while handling draft mutations", async () => {
        const { el, editor, plugins } = await setupEditor(`<p>[]c</p>`);
        const historyPlugin = plugins.get("history");
        expect(editor.shared.history.getCommits().length).toBe(1);
        const p = el.querySelector("p");
        // draft to save
        p.append(document.createTextNode("d"));
        expect(getContent(el)).toBe(`<p>[]cd</p>`);
        const savepoint = editor.shared.history.makeSavePoint();
        // commit to revert
        editor.shared.dom.insert("z");
        editor.shared.history.commit();
        let commits = editor.shared.history.getCommits();
        expect(commits.length).toBe(2);
        const zCommit = commits.at(-1);
        // draft to discard
        p.append(document.createTextNode("e"));
        expect(getContent(el)).toBe(`<p>z[]cde</p>`);
        savepoint();
        expect(getContent(el)).toBe(`<p>[]cd</p>`);
        commits = editor.shared.history.getCommits();
        expect(commits.length).toBe(3);
        expect(commits.at(-2)).toBe(zCommit);
        expect(historyPlugin.discardedCommits.has(zCommit.id)).toBe(true);
        expect(commits.at(-1).type).toBe(HISTORY_COMMIT_TYPES.RESTORE);
        undo(editor);
        expect(getContent(el)).toBe(`<p>[]c</p>`);
        redo(editor);
        // `d` was still a draft that got discarded on undo
        expect(getContent(el)).toBe(`<p>[]c</p>`);
    });
    test.todo("makeSavePoint should correctly revert mutations (2)", async () => {
        // TODO @phoenix: ensure that this spec also applies to complete commits (with undo/redo).
        // In the meantime, avoid adding observed DOM nodes to disconnected nodes as this is not fully
        // supported.
        // Before, the makeSavePoint method was reverting all the current mutations to finally re-apply
        // the old ones.
        // The current limitation of the editor is that newly created element that is not connected to
        // the DOM is not observed by the MutationObserver. The list of mutations resulted from an
        // operation can therefore be incomplete and cannot be re-applied. The goal of this test is to
        // verify that the makeSavePoint does not revert more mutation that it should.

        const { el, plugins } = await setupEditor("<p>this is another paragraph with color 2</p>");

        const history = plugins.get("history");
        const p = queryOne("p");
        const font = document.createElement("font");
        // The following line cause a REMOVE since the child does not belong to the p element anymore
        // The font element is not observed by the mutation observer, the ADD mutation is therefore not
        // recorded.
        font.appendChild(p.childNodes[0]);
        p.before(font);
        const numberOfCommits = history.commits.length;
        const savePoint = history.makeSavePoint();
        savePoint();
        expect(getContent(el)).toBe("<font>this is another paragraph with color 2</font><p></p>");
        expect(history.commits.length).toBe(numberOfCommits);
    });
    test("makeSavePoint should correctly revert mutations and restore the history", async () => {
        const { el, editor } = await setupEditor(`<p>a[]</p>`);
        await insertText(editor, "b");
        expect(getContent(el)).toBe(`<p>ab[]</p>`);

        undo(editor);
        expect(getContent(el)).toBe(`<p>a[]</p>`);

        const restore = editor.shared.history.makeSavePoint();
        await insertText(editor, "c");
        expect(getContent(el)).toBe(`<p>ac[]</p>`);

        restore();
        expect(getContent(el)).toBe(`<p>a[]</p>`);

        redo(editor);
        expect(getContent(el)).toBe(`<p>ab[]</p>`);
    });
    test("makeSavePoint restores a selection invalidated by the reverted mutations", async () => {
        const { el, editor } = await setupEditor(`<p>abc</p>`);
        setSelection({
            anchorNode: el.firstChild,
            anchorOffset: 0,
            focusNode: el.firstChild,
            focusOffset: 1,
        });
        editor.shared.selection.stageSelection();
        const restore = editor.shared.history.makeSavePoint();
        editor.shared.format.requestFormat("underline", { applyStyle: true, commit: false });
        restore();
        expect(getContent(el)).toBe(`<p>[abc]</p>`);
    });
    test("makeSavePoint restores a selection in a node added by draft mutations", async () => {
        const { el, editor } = await setupEditor("<p>[]a</p>");

        // Uncommitted change before save point: []a -> ab[]
        const b = document.createTextNode("b");
        el.querySelector("p").append(b);
        setSelection({ anchorNode: b, anchorOffset: 1 });
        const restore = editor.shared.history.makeSavePoint();

        // Committed change after save point: []a -> abc[]
        editor.shared.dom.insert("c");
        editor.shared.history.commit();
        expect(getContent(el)).toBe("<p>abc[]</p>");

        restore();
        expect(getContent(el)).toBe("<p>ab[]</p>");
    });
    test("makeSavePoint does not set a selection if there was none", async () => {
        const { el, editor } = await setupEditor("<p>a</p>");
        const restore = editor.shared.history.makeSavePoint();
        el.querySelector("p").append(document.createTextNode("b"));
        restore();
        expect(getContent(el)).toBe("<p>a</p>");
        expect(document.getSelection().anchorNode).toBe(null);
    });
    test("makeSavePoint records the changes that plugins make while restoring it", async () => {
        let p;
        const { el, editor } = await setupEditor("<p>[]a</p>", {
            config: {
                resources: {
                    on_revert_history_commit_handlers: () => {
                        p.dataset.restored = "true";
                    },
                },
            },
        });
        p = el.querySelector("p");
        const restore = editor.shared.history.makeSavePoint();
        await insertText(editor, "b");
        restore();
        expect(getContent(el)).toBe('<p data-restored="true">[]a</p>');
        // The restore commit holds the change made while restoring.
        const { type, changes } = editor.shared.history.getCommits().at(-1);
        expect(type).toBe(HISTORY_COMMIT_TYPES.RESTORE);
        expect(
            changes.mutations.some(({ attributeName }) => attributeName === "data-restored")
        ).toBe(true);

        // Applying the restore commit, which reverts its changes, makes it too.
        const commits = JSON.parse(JSON.stringify(editor.shared.history.getCommits()));
        editor.shared.history.reset(commits);
        expect(el.querySelector("p").outerHTML).toBe('<p data-restored="true">a</p>');
    });
});

describe("makePreviewableOperation", () => {
    for (const method of ["makePreviewableOperation", "makePreviewableAsyncOperation"]) {
        test(`${method} captures the live cursor without losing uncommitted mutations`, async () => {
            const { editor, el } = await setupEditor("<p>a[]bcd</p>");
            const p = el.querySelector("p");

            // Uncommitted change: <p>a[]bcd</p> -> <p data-pending="1">abc[]d</p>
            p.dataset.pending = "1";
            setSelection({ anchorNode: p.firstChild, anchorOffset: 3 });

            // Preview: <p data-pending="1">abc[]d</p> -> <p data-pending="1" data-preview="2">[]abcd</p>
            const operation = editor.shared.history[method](() => {
                p.dataset.preview = "2";
                setSelection({ anchorNode: p.firstChild, anchorOffset: 0 });
            });
            await operation.preview();
            expect(getContent(el)).toBe('<p data-pending="1" data-preview="2">[]abcd</p>');

            // A commit was made with the previewed selection and all the mutations.
            const { changes, state } = editor.shared.history.getCommits().at(-1);
            expect(state.selection.anchorOffset).toBe(3);
            expect(state.selection.focusOffset).toBe(3);
            const changedAttributes = changes.mutations.map((mutation) => mutation.attributeName);
            expect(changedAttributes.includes("data-pending")).toBe(true);
            expect(changedAttributes.includes("data-preview")).toBe(true);

            // Reverting the operation restores the state before the preview.
            await operation.revert();
            expect(getContent(el)).toBe('<p data-pending="1">abc[]d</p>');
        });
    }

    test("makePreviewableOperation correctly revert previews", async () => {
        const { plugins } = await setupEditor(`<div id="test"></div>`);

        const history = plugins.get("history");
        const domObserver = plugins.get("domObserver");
        const div = queryOne("#test");
        const previewableAddParagraph = history.makePreviewableOperation((elemId) => {
            const newElem = document.createElement("p");
            newElem.setAttribute("id", elemId);
            div.appendChild(newElem);
        });
        let numberOfCommits = history.commits.length;
        const numberOfCurrentMutations = domObserver.mutations.length;
        previewableAddParagraph.preview("first");
        // commit added by the preview
        numberOfCommits += 1;
        await animationFrame();
        expect(history.commits.length).toBe(numberOfCommits);
        expect("#first").toHaveCount(1);
        previewableAddParagraph.preview("second");
        // commit added by the revert of the first preview and the second preview
        numberOfCommits += 2;
        await animationFrame();
        expect(history.commits.length).toBe(numberOfCommits);
        expect("#first").toHaveCount(0);
        expect("#second").toHaveCount(1);
        previewableAddParagraph.revert();
        // commit added by the revert
        numberOfCommits += 1;
        await animationFrame();
        expect("#first").toHaveCount(0);
        expect("#second").toHaveCount(0);
        expect(history.commits.length).toBe(numberOfCommits);
        expect(domObserver.mutations.length).toBe(numberOfCurrentMutations);
    });

    test("makePreviewableOperation correctly commit operation", async () => {
        const { plugins } = await setupEditor(`<div id="test"></div>`);

        const history = plugins.get("history");
        const div = queryOne("#test");
        const previewableAddParagraph = history.makePreviewableOperation((elemId) => {
            const newElem = document.createElement("p");
            newElem.setAttribute("id", elemId);
            div.appendChild(newElem);
        });
        let numberOfCommits = history.commits.length;
        previewableAddParagraph.preview("first");
        // commit added by the preview
        numberOfCommits += 1;
        await animationFrame();
        expect(history.commits.length).toBe(numberOfCommits);
        expect("#first").toHaveCount(1);
        previewableAddParagraph.commit("second");
        // commit added by the revert due to the commit and the commit in itself
        numberOfCommits += 2;
        await animationFrame();
        expect("#first").toHaveCount(0);
        expect("#second").toHaveCount(1);
        expect(history.commits.length).toBe(numberOfCommits);
    });
});

describe("shortcut", () => {
    test("undo/redo with shortcut", async () => {
        const { editor, el } = await setupEditor(`<p>[]</p>`);

        await insertText(editor, "a");
        await ensureDistinctHistoryCommit();
        await insertText(editor, "b");
        await ensureDistinctHistoryCommit();
        await insertText(editor, "c");
        await ensureDistinctHistoryCommit();
        await press(["ctrl", "z"]);
        await press(["cmd", "z"]);
        expect(getContent(el)).toBe("<p>ab[]</p>");
        await press(["ctrl", "z"]);
        expect(getContent(el)).toBe("<p>a[]</p>");

        await press(["ctrl", "y"]);
        expect(getContent(el)).toBe("<p>ab[]</p>");
        await press(["ctrl", "y"]);
        expect(getContent(el)).toBe("<p>abc[]</p>");

        await press(["ctrl", "shift", "z"]);
        expect(getContent(el)).toBe("<p>abc[]</p>");
    });

    test("undo/redo with shortcut on macOS", async () => {
        mockUserAgent("mac");
        const { editor, el } = await setupEditor(`<p>[]</p>`);

        await insertText(editor, "a");
        await ensureDistinctHistoryCommit();
        await insertText(editor, "b");
        await ensureDistinctHistoryCommit();
        await insertText(editor, "c");

        expect(getContent(el)).toBe("<p>abc[]</p>");
        await press(["cmd", "z"]);
        expect(getContent(el)).toBe("<p>ab[]</p>");
        await press(["cmd", "z"]);
        expect(getContent(el)).toBe("<p>a[]</p>");

        await press(["cmd", "y"]);
        expect(getContent(el)).toBe("<p>ab[]</p>");

        await press(["cmd", "shift", "z"]);
        expect(getContent(el)).toBe("<p>abc[]</p>");
    });

    test("canUndo canRedo", async () => {
        const state = {};
        const onChange = () => {
            state.canUndo = editor.shared.history.canUndo();
            state.canRedo = editor.shared.history.canRedo();
        };
        const { editor, el } = await setupEditor(`<p>[]</p>`, {
            config: { onChange },
        });
        expect(state).toEqual({});
        await insertText(editor, "a");
        expect(state).toEqual({ canUndo: true, canRedo: false });
        execCommand(editor, "historyUndo");
        expect(state).toEqual({ canUndo: false, canRedo: true });
        execCommand(editor, "historyRedo");
        expect(state).toEqual({ canUndo: true, canRedo: false });
        execCommand(editor, "historyUndo");
        expect(state).toEqual({ canUndo: false, canRedo: true });
        await insertText(editor, "b");
        expect(state).toEqual({ canUndo: true, canRedo: false });
        expect(getContent(el)).toBe("<p>b[]</p>");
    });

    test("use on_mutations_staged_handlers resource", async () => {
        const onChange = () => {
            expect.step("onchange");
        };
        const resources = {
            on_mutations_staged_handlers: () => {
                expect.step("handleNewRecords");
            },
            on_content_updated_handlers: () => {
                expect.step("contentUpdated");
            },
            normalize_processors: (root) => {
                expect.step("normalize");
                root.classList.add("test");
                return root;
            },
        };
        const { editor } = await setupEditor(`<p>[]</p>`, {
            config: { onChange, resources },
        });
        expect.verifySteps(["normalize", "contentUpdated"]);
        await insertText(editor, "a");
        expect.verifySteps([
            // mutations for "a" insertion register new records for the current commit
            "handleNewRecords",
            "normalize",
            // mutations for the hint removal are filtered out (no registered record)
            "contentUpdated",
            "onchange",
        ]);
    });

    test("on_mutations_staged_handlers announces the changes made before a normalization", async () => {
        const announced = [];
        const resources = {
            on_mutations_staged_handlers: (mutations) => announced.push(...mutations),
        };
        const { editor } = await setupEditor(`<p>a[bc]d</p>`, { config: { resources } });
        // Like dropping editor content: inserting it normalizes it right after
        // the selection is deleted, before the observer reports the deletion.
        editor.shared.delete.deleteSelection();
        editor.shared.dom.insert(parseHTML(editor.document, "<b>x</b>"));
        editor.shared.history.commit();

        const { mutations } = editor.shared.history.getCommits().at(-1).changes;
        const newMutations = mutations.filter(({ isAutomatic }) => !isAutomatic);
        expect(newMutations.length).toBeGreaterThan(0);
        // The commit holds copies of the announced mutations.
        for (const mutation of newMutations) {
            expect(announced).toInclude(mutation);
        }
    });
});

describe("destroy", () => {
    test("Mutations are not observed after history plugin is destroyed", async () => {
        // Observer is disconnected during cleanup.
        class TestPlugin extends Plugin {
            // Added history dependency so that this plugin is loaded after and unloaded before.
            static dependencies = ["history", "dom"];
            static id = "test";
            resources = {
                is_mutation_savable_predicates: this.isMutationSavable.bind(this),
            };
            /**
             * @param {import("../src/core/dom_observer_plugin").NativeMutation} mutation
             * @returns {boolean | undefined}
             */
            isMutationSavable(mutation) {
                if (
                    mutation.type === NATIVE_MUTATION_TYPES.CHILD_LIST &&
                    mutation.addedNodes.length === 1 &&
                    mutation.addedNodes[0].nodeType === Node.ELEMENT_NODE &&
                    mutation.addedNodes[0].matches(".test")
                ) {
                    expect.step("dispatch");
                    return false;
                }
            }
            destroy() {
                this.dependencies.dom.insert(
                    parseHTML(this.document, `<div class="test oe_unbreakable">destroyed</div>`)
                );
            }
        }
        const { editor } = await setupEditor(`<div class="oe_unbreakable">a[]b</div>`, {
            config: { includePlugins: [TestPlugin] },
        });
        // Ensure dispatch when plugins are alive.
        editor.shared.dom.insert(
            parseHTML(editor.document, `<div class="test oe_unbreakable">destroyed</div>`)
        );
        await animationFrame();
        expect.verifySteps(["dispatch"]);
        editor.destroy();
        await animationFrame();
        expect.verifySteps([]);
    });
});

describe("history data", () => {
    const makeBasicHandlers = (id) => ({
        apply: (label) => expect.step(`apply ${id} ${label}`),
        revert: (label) => expect.step(`revert ${id} ${label}`),
    });
    // The data of a basic changes property sets a value: it holds the value
    // before and after the change.
    const makeBasicChangesProperties = (...ids) =>
        Object.fromEntries(
            ids.map((id) => [
                id,
                beforeAfterHistoryProperty((value) => expect.step(`${id} = ${value}`)),
            ])
        );
    const makeBasicStateProperties = (...ids) =>
        ids.map((id) => ({ id, ...makeBasicHandlers(id) }));
    const emptyP = "<p>[]<br></p>";
    async function setupEditorWithHistoryProperties({
        content = emptyP,
        changes = {},
        state = [],
    }) {
        const resources = {
            history_changes_properties: changes,
            history_state_properties: state,
        };
        const { editor, el, plugins } = await setupEditor(content, { config: { resources } });
        return { editor, el, plugins, history: editor.shared.history };
    }

    test("staged values are collected into the next commit", async () => {
        const { history } = await setupEditorWithHistoryProperties({
            changes: makeBasicChangesProperties("changes1", "changes2"),
            state: makeBasicStateProperties("state1", "state2"),
        });

        // Stage state: state1 = 1. Unlike changes, state isn't applied.
        history.stage("state1", 1);
        expect.verifySteps([]);
        expect(history.getStaged("state1")).toBe(1);

        // No change was made -> nothing to commit. Keep the state.
        expect(history.commit()).toBe(false);
        expect(history.canUndo()).toBe(false);
        expect(history.getStaged("state1")).toBe(1);

        // Make a change.
        history.stage("changes1", { before: 1, after: 2 });
        expect.verifySteps(["changes1 = 2"]);

        // Commit the change and the state changed earlier.
        const { changes, state } = history.commit();
        expect(changes.changes1).toEqual([{ before: 1, after: 2 }]);
        expect("changes2" in changes).toBe(false);
        expect(state.state1).toBe(1);
        expect("state2" in state).toBe(false);

        // The values are reset for the next commit.
        expect(history.getStaged("changes1")).toBe(undefined);
        expect(history.getStaged("state1")).toBe(undefined);
    });

    test("can still stage values when the draft is being collected", async () => {
        let history;
        const { editor } = await setupEditor(`<p>[]x</p>`, {
            config: {
                resources: {
                    history_changes_properties: makeBasicChangesProperties("changes1"),
                    history_state_properties: makeBasicStateProperties("state1"),
                    on_will_collect_history_draft_handlers: (type) => {
                        history.stage("state1", `${type} commit`);
                    },
                },
            },
        });
        history = editor.shared.history;

        history.stage("changes1", { before: 0, after: 1 });
        expect.verifySteps(["changes1 = 1"]);

        const commit = history.commit();
        expect(commit.state.state1).toBe("standard commit");

        history.undo();
        expect.verifySteps(["changes1 = 0", "revert state1 standard commit"]);
        expect(history.getCommits().at(-1).state.state1).toBe("undo commit");
    });

    test("discarding changes reverts them but preserves state", async () => {
        const { history } = await setupEditorWithHistoryProperties({
            changes: makeBasicChangesProperties("changes1"),
            state: makeBasicStateProperties("state1"),
        });

        // Apply and stage a change without committing.
        history.stage("changes1", { before: 0, after: 1 });
        expect.verifySteps(["changes1 = 1"], { message: "The change was applied." });
        expect(history.getStaged("changes1")).toEqual([{ before: 0, after: 1 }], {
            message: "The change was staged.",
        });

        // Stage state without committing.
        history.stage("state1", 2);
        expect(history.getStaged("state1")).toBe(2, { message: "The state was staged." });

        // Stash the uncommitted changes to discard them.
        history.stash();
        expect.verifySteps(["changes1 = 0"], { message: "The change was reverted." });
        expect(history.getStaged("changes1")).toBe(undefined, { message: "The data was reset." });
        expect(history.getStaged("state1")).toBe(2, { message: "The state was preserved." });
    });

    test("staging data that is already applied adds it to the staged data", async () => {
        const { history } = await setupEditorWithHistoryProperties({
            changes: makeBasicChangesProperties("changes1"),
        });

        history.stage("changes1", { before: 0, after: 1 });
        expect.verifySteps(["changes1 = 1"]);

        // Stage data that is already applied: it isn't applied again.
        history.stage("changes1", { before: 1, after: 2 }, { isApplied: true });
        expect.verifySteps([]);
        const stagedData = [
            { before: 0, after: 1 },
            { before: 1, after: 2 },
        ];
        expect(history.getStaged("changes1")).toEqual(stagedData, {
            message: "The data was added to the data staged before.",
        });

        // The commit holds both, so undo reverts both, last first.
        expect(history.commit().changes.changes1).toEqual(stagedData);
        history.undo();
        expect.verifySteps(["changes1 = 1", "changes1 = 0"]);
    });

    test("undo and redo commits hold the data they replay", async () => {
        const { history } = await setupEditorWithHistoryProperties({
            changes: makeBasicChangesProperties("changes1"),
        });
        history.stage("changes1", { before: 0, after: 1 });
        history.stage("changes1", { before: 1, after: 2 });
        const { changes } = history.commit();
        expect.verifySteps(["changes1 = 1", "changes1 = 2"]);

        // The undo commit holds the data it reverted, as it was committed:
        // applying it reverts it, last first, as the undo did.
        history.undo();
        expect.verifySteps(["changes1 = 1", "changes1 = 0"]);
        const undoCommit = history.getCommits().at(-1);
        expect(undoCommit.type).toBe(HISTORY_COMMIT_TYPES.UNDO);
        expect(undoCommit.changes).toEqual(changes);

        // The redo commit reverts the undo commit: it holds the same data, which
        // applying it applies.
        history.redo();
        expect.verifySteps(["changes1 = 1", "changes1 = 2"]);
        const redoCommit = history.getCommits().at(-1);
        expect(redoCommit.type).toBe(HISTORY_COMMIT_TYPES.REDO);
        expect(redoCommit.changes).toEqual(changes);

        // Resetting the history applies the commits.
        const commits = JSON.parse(JSON.stringify(history.getCommits()));
        history.reset(commits);
        expect.verifySteps([
            "changes1 = 1",
            "changes1 = 2",
            "changes1 = 1",
            "changes1 = 0",
            "changes1 = 1",
            "changes1 = 2",
        ]);
    });

    test("undo and redo record data without before and after values", async () => {
        const apply = ({ value }) => expect.step(`changes1 = ${value}`);
        const { history } = await setupEditorWithHistoryProperties({
            changes: { changes1: { apply, revert: ({ value }) => apply({ value: !value }) } },
        });
        history.stage("changes1", { value: true });
        expect.verifySteps(["changes1 = true"]);
        history.commit();

        // The undo and redo commits hold the data they replay as it is.
        history.undo();
        expect.verifySteps(["changes1 = false"]);
        history.redo();
        expect.verifySteps(["changes1 = true"]);
        for (const { changes } of history.getCommits().slice(-2)) {
            expect(changes.changes1).toEqual([{ value: true }]);
        }

        // Resetting the history applies the undo commit by reverting its data.
        const commits = JSON.parse(JSON.stringify(history.getCommits()));
        history.reset(commits);
        expect.verifySteps(["changes1 = true", "changes1 = false", "changes1 = true"]);
    });

    test("undo and redo call state hooks, which can stage the state of their commit", async () => {
        const { history } = await setupEditorWithHistoryProperties({
            changes: makeBasicChangesProperties("changes1"),
            state: {
                id: "state1",
                apply: (value) => {
                    expect.step(`apply state1 ${value}`);
                },
                revert: (value) => {
                    expect.step(`revert state1 ${value}`);
                    history.stage("state1", "staged while reverting");
                },
            },
        });

        // Commit a change, with state.
        history.stage("state1", "A");
        history.stage("changes1", { before: 0, after: 1 });
        expect.verifySteps(["changes1 = 1"]);
        history.commit();

        // Commit another change, without state.
        history.stage("changes1", { before: 1, after: 2 });
        expect.verifySteps(["changes1 = 2"]);
        history.commit();

        // Undo the change without state.
        history.undo();
        expect.verifySteps(["changes1 = 1"]);

        // Undo the change with state.
        history.undo();
        expect.verifySteps(["changes1 = 0", "revert state1 A"]);
        // Reverting the state staged a new state, which is included in the
        // "undo" commit.
        expect(history.getCommits().at(-1).state.state1).toBe("staged while reverting");

        // Redo the undo commit -> revert the state that was committed with it.
        history.redo();
        expect.verifySteps(["changes1 = 1", "revert state1 staged while reverting"]);
    });

    test("restoring a save point brings the draft back", async () => {
        const { history } = await setupEditorWithHistoryProperties({
            changes: makeBasicChangesProperties("changes1"),
            state: makeBasicStateProperties("state1", "state2"),
        });

        // Make a change and stage state, without committing.
        history.stage("state1", "A");
        history.stage("changes1", { before: 0, after: 1 });
        expect.verifySteps(["changes1 = 1"]);

        const restore = history.makeSavePoint();

        // Make another change and stage state1 again, along with state2 this time.
        history.stage("state1", "B");
        history.stage("state2", "X");
        history.stage("changes1", { before: 1, after: 2 });
        expect.verifySteps(["changes1 = 2"]);

        // Restore to the save point: all staged changes are discarded, then
        // applied again up to the savepoint.
        restore();
        expect.verifySteps(["changes1 = 1", "changes1 = 0", "changes1 = 1"]);

        expect(history.getStaged("changes1")).toEqual([{ before: 0, after: 1 }], {
            message: "The staged data is what was applied.",
        });
        // Metadata is staged back.
        expect(history.getStaged("state1")).toBe("A", {
            message: "The state is the same as at the save point (state1)",
        });
        expect(history.getStaged("state2")).toBe(undefined, {
            message: "The state is the same as at the save point (state2)",
        });
    });

    test("changes properties are discarded and replayed in resource order", async () => {
        const { editor } = await setupEditor("<p>[]<br></p>", {
            config: {
                resources: {
                    history_changes_properties: [
                        withSequence(30, makeBasicChangesProperties("30")),
                        makeBasicChangesProperties("default"),
                        withSequence(0, makeBasicChangesProperties("0")),
                        withSequence(10, makeBasicChangesProperties("10")),
                    ],
                },
            },
        });
        const history = editor.shared.history;

        // Apply the properties out of sequence.
        for (const id of ["30", "default", "0", "10"]) {
            history.stage(id, { before: null, after: id });
            expect.verifySteps([`${id} = ${id}`]);
        }
        history.stage("default", { before: "default", after: "default2" });
        expect.verifySteps(["default = default2"]);

        history.stash();
        expect.verifySteps(
            ["0 = null", "default = default", "default = null", "10 = null", "30 = null"],
            { message: "Properties were reverted in order (and operation order reversed)." }
        );
        history.unstash();
        expect.verifySteps(
            ["0 = 0", "default = default", "default = default2", "10 = 10", "30 = 30"],
            { message: "Properties were reapplied in order." }
        );
    });

    test("a state property without handlers can be declared by its id", async () => {
        const { history } = await setupEditorWithHistoryProperties({
            changes: makeBasicChangesProperties("changes1"),
            state: ["state1", ...makeBasicStateProperties("state2")],
        });

        history.stage("state1", "A");
        history.stage("state2", "X");
        history.stage("changes1", { before: 0, after: 1 });
        expect.verifySteps(["changes1 = 1"]);
        const { state } = history.commit();
        expect(state.state1).toBe("A");
        expect(state.state2).toBe("X");

        history.undo();
        expect.verifySteps(["changes1 = 0", "revert state2 X"]);
    });

    test("unknown data is rejected", async () => {
        patchWithCleanup(console, {
            warn: (message) => expect.step(message),
        });
        const { history } = await setupEditorWithHistoryProperties({
            state: makeBasicStateProperties("state1"),
        });

        // Don't stage an unknown proprety.
        history.stage("state2", 1);
        expect.verifySteps(["Cannot stage unknown history data: state2"]);
        expect(history.getStaged("state2")).toBe(undefined);
        expect.verifySteps(["Cannot get the data for an unknown history property: state2"]);
    });

    test("staging a value stages a copy of it", async () => {
        const { history } = await setupEditorWithHistoryProperties({
            changes: makeBasicChangesProperties("changes1"),
            state: makeBasicStateProperties("state1"),
        });
        const state = { value: 1 };
        const data = { value: 1 };
        history.stage("state1", state);
        history.stage("changes1", data, { isApplied: true });

        // Altering the values afterwards doesn't alter the staged ones.
        state.value = 2;
        data.value = 2;
        expect(history.getStaged("state1")).toEqual({ value: 1 });
        expect(history.getStaged("changes1")).toEqual([{ value: 1 }]);
    });

    test("values that can't be serialized are staged with a warning", async () => {
        const { el, history } = await setupEditorWithHistoryProperties({
            changes: makeBasicChangesProperties("changes1"),
            state: makeBasicStateProperties("state1"),
        });
        patchWithCleanup(console, { warn: (message) => expect.step(message) });
        const p = el.firstChild;

        history.stage("state1", p);
        expect.verifySteps(["The data staged for history property state1 can't be serialized."]);
        expect(history.getStaged("state1")).toBe(p);

        history.stage("changes1", { before: null, after: p });
        expect.verifySteps([
            "The data staged for history property changes1 can't be serialized.",
            "changes1 = [object HTMLParagraphElement]",
        ]);
    });

    describe("custom operations", () => {
        const TEST_VALUE_ID = "test_value";
        async function setupEditorWithValueHistoryTesting(content = "<p>[]<br></p>") {
            let value = 0;
            const { el, editor } = await setupEditorWithHistoryProperties({
                content,
                changes: {
                    [TEST_VALUE_ID]: beforeAfterHistoryProperty((newValue, { label }) => {
                        value = newValue;
                        expect.step(`${label || "value"} = ${value}`);
                        return value;
                    }),
                },
            });
            const setValue = (after, label = "") =>
                editor.shared.history.stage(TEST_VALUE_ID, { before: value, after, label });
            return { el, editor, value: { set: setValue, get: () => value } };
        }

        test("undo and redo custom operations without mutations", async () => {
            const { el, editor, value } = await setupEditorWithValueHistoryTesting("<p>[]c</p>");
            // Perform and commit a mutation.
            await insertText(editor, "a");

            // 0 -> 1.
            value.set(1);
            expect(value.get()).toBe(1);
            expect.verifySteps(["value = 1"]);
            editor.shared.history.commit();

            // Revert it: 1 -> 0.
            undo(editor);
            expect(value.get()).toBe(0);
            expect(getContent(el)).toBe(`<p>a[]c</p>`);
            expect.verifySteps(["value = 0"]);

            // Apply it again: 0 -> 1.
            redo(editor);
            expect(value.get()).toBe(1);
            expect.verifySteps(["value = 1"]);

            // Revert it again: 1 -> 0.
            undo(editor);
            expect(value.get()).toBe(0);
            expect(getContent(el)).toBe(`<p>a[]c</p>`);
            expect.verifySteps(["value = 0"]);

            // Revert the mutation.
            undo(editor);
            expect(getContent(el)).toBe(`<p>[]c</p>`);
            // The value shouldn't have changed.
            expect(value.get()).toBe(0);
            expect.verifySteps([]);
        });
        test("undo custom operations in reverse order", async () => {
            const { editor, value } = await setupEditorWithValueHistoryTesting();
            // 0 -> 1.
            value.set(1, "A");
            expect(value.get()).toBe(1);
            expect.verifySteps(["A = 1"]);

            // 1 -> 2.
            value.set(2, "B");
            expect(value.get()).toBe(2);
            expect.verifySteps(["B = 2"]);
            editor.shared.history.commit();

            // Revert the second then the first: 2 -> 1 -> 0.
            undo(editor);
            expect(value.get()).toBe(0);
            expect.verifySteps(["B = 1", "A = 0"]);

            // Apply the first then the second: 0 -> 1 -> 2.
            redo(editor);
            expect(value.get()).toBe(2);
            expect.verifySteps(["A = 1", "B = 2"]);

            // Revert the second then the first again: 2 -> 1 -> 0.
            undo(editor);
            expect(value.get()).toBe(0);
            expect.verifySteps(["B = 1", "A = 0"]);
        });
        test("stash and unstash staged custom operations in order", async () => {
            const { editor, value } = await setupEditorWithValueHistoryTesting();
            // 0 -> 1.
            value.set(1, "A");
            expect(value.get()).toBe(1);
            expect.verifySteps(["A = 1"]);

            // 1 -> 2.
            value.set(2, "B");
            expect(value.get()).toBe(2);
            expect.verifySteps(["B = 2"]);

            // Revert the second then the first: 2 -> 1 -> 0.
            editor.shared.history.stash();
            expect(value.get()).toBe(0);
            expect(editor.shared.history.canRedo()).toBe(false);
            expect.verifySteps(["B = 1", "A = 0"]);

            // Apply the first then the second: 0 -> 1 -> 2.
            editor.shared.history.unstash();
            expect(value.get()).toBe(2);
            expect(editor.shared.history.canUndo()).toBe(false);
            expect.verifySteps(["A = 1", "B = 2"]);

            // Revert the second then the first: 2 -> 1 -> 0.
            editor.shared.history.stash();
            expect(value.get()).toBe(0);
            expect.verifySteps(["B = 1", "A = 0"]);

            // Apply the first then the second: 0 -> 1 -> 2.
            editor.shared.history.unstash();
            expect(value.get()).toBe(2);
            expect.verifySteps(["A = 1", "B = 2"]);

            // Once committed, stashing only affects staged changes.
            editor.shared.history.commit();

            // Do nothing.
            editor.shared.history.stash();
            expect(value.get()).toBe(2);
            expect.verifySteps([]);

            // Revert the second then the first: 2 -> 1 -> 0.
            undo(editor);
            expect(value.get()).toBe(0);
            expect.verifySteps(["B = 1", "A = 0"]);

            // Apply the first then the second: 0 -> 1 -> 2.
            redo(editor);
            expect(value.get()).toBe(2);
            expect.verifySteps(["A = 1", "B = 2"]);
        });
        test("save points restore staged custom operations", async () => {
            const { editor, value } = await setupEditorWithValueHistoryTesting();
            // 0 -> 1.
            value.set(1, "A");
            expect.verifySteps(["A = 1"]);

            const restore = editor.shared.history.makeSavePoint();

            // 1 -> 2.
            value.set(2, "B");
            expect.verifySteps(["B = 2"]);

            editor.shared.history.commit();

            // Restore value at save point: 2 -> 1
            restore();
            expect(value.get()).toBe(1);
            expect.verifySteps([
                // The staged changes first are reverted.
                "B = 1",
                "A = 0",
                // Then we apply changes up to the save point.
                "A = 1",
            ]);

            // Stash the uncommitted changes -> restore initial value: 1 -> 0.
            editor.shared.history.stash();
            expect(value.get()).toBe(0);
            expect.verifySteps(["A = 0"]);

            // Unstash back to save point and no further: 0 -> 1.
            editor.shared.history.unstash();
            expect(value.get()).toBe(1);
            expect.verifySteps(["A = 1"]);
        });
        test("staged operations run once per history operation", async () => {
            const { editor, value } = await setupEditorWithValueHistoryTesting();
            const result = value.set(1);
            // The original operation was applied, and staging returned what
            // applying it returned.
            expect(result).toBe(1);
            expect.verifySteps(["value = 1"]);

            // Stashing reverts it.
            editor.shared.history.stash();
            expect.verifySteps(["value = 0"]);

            // Unstashing re-applies it.
            editor.shared.history.unstash();
            expect.verifySteps(["value = 1"]);

            // Committing doesn't re-apply anything.
            editor.shared.history.commit();
            expect.verifySteps([]);

            // Undoing reverts the committed operation.
            undo(editor);
            expect.verifySteps(["value = 0"]);

            // Redoing re-applies the committed operation.
            redo(editor);
            expect.verifySteps(["value = 1"]);

            // Undoing again reverts the committed operation again.
            undo(editor);
            expect.verifySteps(["value = 0"]);

            // Redoing again re-applies the committed operation again.
            redo(editor);
            expect.verifySteps(["value = 1"]);
        });
        test("operations are replayed after the DOM mutations of their commit", async () => {
            let paragraph;
            // The data holds whether the operation is applied.
            const version = beforeAfterHistoryProperty((isApplied) => {
                expect(paragraph.isConnected).toBe(isApplied, {
                    message: isApplied
                        ? "Redo adds the paragraph again before applying the operation."
                        : "Undo removes the paragraph before reverting the operation.",
                });
                expect.step(isApplied ? "apply" : "revert");
            });
            const { editor, el } = await setupEditorWithHistoryProperties({
                content: `<p>[]a</p>`,
                changes: { version },
            });
            paragraph = editor.document.createElement("p");

            // In the same commit, add a paragraph and apply an operation that
            // depends on it.
            el.append(paragraph);
            editor.shared.history.stage("version", { before: false, after: true });
            expect.verifySteps(["apply"]);
            editor.shared.history.commit();

            editor.shared.history.undo();
            expect.verifySteps(["revert"]);

            editor.shared.history.redo();
            expect.verifySteps(["apply"]);
        });
        test("operations stage a serializable copy of their data", async () => {
            const { editor } = await setupEditorWithValueHistoryTesting();
            const data = { before: 0, after: 1, label: "" };

            // Stage a change.
            editor.shared.history.stage(TEST_VALUE_ID, data);
            expect.verifySteps(["value = 1"]);

            // Change the original data object after staging, then
            data.after = 99;

            // The committed data doesn't include the change made after staging.
            const commit = editor.shared.history.commit();
            expect(commit.changes[TEST_VALUE_ID]).toEqual([{ before: 0, after: 1, label: "" }]);

            // The committed data is serializable.
            expect(JSON.parse(JSON.stringify(commit.changes[TEST_VALUE_ID]))).toEqual(
                commit.changes[TEST_VALUE_ID]
            );
        });
        test("replay serializable operations after resetting from commits", async () => {
            const { editor, value } = await setupEditorWithValueHistoryTesting();
            const history = editor.shared.history;

            value.set(1);
            history.commit();
            const commits = JSON.parse(JSON.stringify(history.getCommits()));
            expect.verifySteps(["value = 1"]);

            history.reset(commits);
            expect(value.get()).toBe(1);
            expect.verifySteps(["value = 1"]);

            undo(editor);
            expect(value.get()).toBe(0);
            expect.verifySteps(["value = 0"]);

            redo(editor);
            expect(value.get()).toBe(1);
            expect.verifySteps(["value = 1"]);
        });
        test("undo and redo commits hold the changes of the commit they reverse", async () => {
            const { editor, value } = await setupEditorWithValueHistoryTesting();
            const history = editor.shared.history;

            // 0 -> 1.
            value.set(1);
            const commit = history.commit();
            expect.verifySteps(["value = 1"]);

            // 1 -> 0 -> 1 -> 0.
            undo(editor);
            redo(editor);
            undo(editor);
            expect.verifySteps(["value = 0", "value = 1", "value = 0"]);
            expect(value.get()).toBe(0);
            for (const { changes } of history.getCommits().slice(-3)) {
                expect(changes[TEST_VALUE_ID]).toEqual(commit.changes[TEST_VALUE_ID]);
            }

            // Resetting the history applies the commits: 0 -> 1 -> 0 -> 1 -> 0.
            const commits = JSON.parse(JSON.stringify(history.getCommits())); // Commits were serialized/unserialized.
            history.reset(commits);
            expect.verifySteps(["value = 1", "value = 0", "value = 1", "value = 0"]);
            expect(value.get()).toBe(0);

            // Redo the last undo commit: 0 -> 1.
            redo(editor);
            expect(value.get()).toBe(1);
            expect.verifySteps(["value = 1"]);
        });
        test("restore commits replay the changes of the commits they revert", async () => {
            const { editor, value } = await setupEditorWithValueHistoryTesting();
            const history = editor.shared.history;

            const restore = history.makeSavePoint();

            // 0 -> 1.
            value.set(1, "A");
            history.commit();
            expect.verifySteps(["A = 1"]);

            // 1 -> 2.
            value.set(2, "B");
            history.commit();
            expect.verifySteps(["B = 2"]);

            // 2 -> 1 -> 0.
            restore();
            expect.verifySteps(["B = 1", "A = 0"]);
            expect(value.get()).toBe(0);
            // The restore commit holds an undo commit per commit it reverted,
            // with the data it reverted. Its changes are theirs.
            const [, commitA, commitB, restoreCommit] = history.getCommits();
            expect(restoreCommit.type).toBe(HISTORY_COMMIT_TYPES.RESTORE);
            expect(restoreCommit.commits.map(({ type }) => type)).toEqual([
                HISTORY_COMMIT_TYPES.UNDO,
                HISTORY_COMMIT_TYPES.UNDO,
            ]);
            expect(restoreCommit.commits.map(({ changes }) => changes[TEST_VALUE_ID])).toEqual([
                commitB.changes[TEST_VALUE_ID],
                commitA.changes[TEST_VALUE_ID],
            ]);
            expect(restoreCommit.changes[TEST_VALUE_ID]).toEqual([
                { before: 1, after: 2, label: "B" },
                { before: 0, after: 1, label: "A" },
            ]);

            // Resetting the history applies the commits: 0 -> 1 -> 2 -> 1 -> 0.
            const commits = JSON.parse(JSON.stringify(history.getCommits())); // Commits were serialized/unserialized.
            history.reset(commits);
            expect.verifySteps(["A = 1", "B = 2", "B = 1", "A = 0"]);
            expect(value.get()).toBe(0);
        });
        test("restore commits replay the commits they revert in the direction of their type", async () => {
            const { editor, value } = await setupEditorWithValueHistoryTesting();

            const restore = editor.shared.history.makeSavePoint();
            value.set(1, "A");
            editor.shared.history.commit();
            expect.verifySteps(["A = 1"]);

            undo(editor);
            expect.verifySteps(["A = 0"]);

            restore(); // Restore before undo and before the commit it undid.

            // Revert the undo (A back to 1), then the commit it undid (A back
            // to 0).
            expect.verifySteps(["A = 1", "A = 0"]);
            expect(value.get()).toBe(0);

            // Reverting the undo redid it, and reverting the commit it undid
            // undid it again: the restore commit holds a redo commit, then an
            // undo commit, with the data of the commit.
            const [, commit, undoCommit, restoreCommit] = editor.shared.history.getCommits();
            expect(restoreCommit.type).toBe(HISTORY_COMMIT_TYPES.RESTORE);
            expect(restoreCommit.commits.map(({ type }) => type)).toEqual([
                HISTORY_COMMIT_TYPES.REDO,
                HISTORY_COMMIT_TYPES.UNDO,
            ]);
            const commitData = commit.changes[TEST_VALUE_ID];
            expect(undoCommit.changes[TEST_VALUE_ID]).toEqual(commitData);
            for (const { changes } of restoreCommit.commits) {
                expect(changes[TEST_VALUE_ID]).toEqual(commitData);
            }
            expect(restoreCommit.changes[TEST_VALUE_ID]).toEqual([...commitData, ...commitData]);

            // Resetting the history applies the commits: 0 -> 1 -> 0 -> 1 -> 0.
            const commits = JSON.parse(JSON.stringify(editor.shared.history.getCommits()));
            editor.shared.history.reset(commits);
            expect.verifySteps(["A = 1", "A = 0", "A = 1", "A = 0"]);
            expect(value.get()).toBe(0);
        });
        test("restore commits revert a restore commit as the commits it holds", async () => {
            const { editor, value } = await setupEditorWithValueHistoryTesting();
            const history = editor.shared.history;

            const restoreOuter = history.makeSavePoint();
            const restoreInner = history.makeSavePoint();
            value.set(1, "A");
            history.commit();
            expect.verifySteps(["A = 1"]);
            undo(editor);
            expect.verifySteps(["A = 0"]);
            restoreInner(); // Apply the undone data, then revert it.
            expect.verifySteps(["A = 1", "A = 0"]);

            // Revert the commits that the inner restore commit holds, last
            // first, then the undo and the commit it undid. The outer restore
            // commit holds a commit for each.
            restoreOuter();
            expect.verifySteps(["A = 1", "A = 0", "A = 1", "A = 0"]);
            expect(value.get()).toBe(0);
            const restoreCommit = history.getCommits().at(-1);
            expect(restoreCommit.commits.map(({ type }) => type)).toEqual([
                HISTORY_COMMIT_TYPES.REDO,
                HISTORY_COMMIT_TYPES.UNDO,
                HISTORY_COMMIT_TYPES.REDO,
                HISTORY_COMMIT_TYPES.UNDO,
            ]);

            // Resetting the history applies the commits: 0 -> 1 -> 0, then
            // 1 -> 0 for the inner restore commit and 1 -> 0 -> 1 -> 0 for the
            // outer one.
            const commits = JSON.parse(JSON.stringify(history.getCommits()));
            history.reset(commits);
            expect.verifySteps([
                "A = 1",
                "A = 0",
                "A = 1",
                "A = 0",
                "A = 1",
                "A = 0",
                "A = 1",
                "A = 0",
            ]);
            expect(value.get()).toBe(0);
        });
    });
});

describe("same text node mutations", () => {
    test("should not record same text mutation", async () => {
        const { el, editor } = await setupEditor(`<p>[]test</p>`);
        const p = el.querySelector("p");
        const textNode = editor.document.createTextNode("a");
        p.append(textNode);
        editor.shared.history.commit();
        expect(getContent(el)).toBe(`<p>[]testa</p>`);
        // Replace text node with a new one with the same content
        p.replaceChild(editor.document.createTextNode("a"), textNode);
        // `commit` returns false when there are no mutations
        expect(editor.shared.history.commit()).toBe(false);
    });
    test("same text node mutation should not break history", async () => {
        const { el, editor } = await setupEditor(`<p>[]hello </p>`);
        const p = el.querySelector("p");
        const textNode = editor.document.createTextNode("world");
        p.append(textNode);
        editor.shared.history.commit();
        expect(getContent(el)).toBe(`<p>[]hello world</p>`);
        // Replace text node with a new one with the same content
        p.replaceChild(editor.document.createTextNode("world"), textNode);
        // It should not create a commit but, the old node should be remapped to
        // the new one and history keep working
        expect(editor.shared.history.commit()).toBe(false);
        editor.shared.history.undo();
        expect(getContent(el)).toBe(`<p>[]hello </p>`);
        editor.shared.history.redo();
        expect(getContent(el)).toBe(`<p>[]hello world</p>`);
    });
    test("same text node mutation on newly added node should not break history", async () => {
        const { el, editor } = await setupEditor(`<p>[]hello </p>`);
        const p = el.querySelector("p");
        const textNode = editor.document.createTextNode("world");
        p.append(textNode);
        expect(getContent(el)).toBe(`<p>[]hello world</p>`);
        p.replaceChild(textNode.cloneNode(true), textNode);
        editor.shared.history.commit();
        expect(getContent(el)).toBe(`<p>[]hello world</p>`);
        editor.shared.history.undo();
        expect(getContent(el)).toBe(`<p>[]hello </p>`);
        editor.shared.history.redo();
        expect(getContent(el)).toBe(`<p>[]hello world</p>`);
    });
});

describe("unobserved mutations", () => {
    const withCommit = (editor, callback) => {
        callback();
        editor.shared.history.commit();
    };

    describe("classes", () => {
        test("unobserved class mutations should not be affected by undo/redo", async () => {
            const { editor } = await setupEditor(`<p>test</p>`);
            /** @type {HTMLElement} */
            const p = editor.editable.querySelector("p");
            withCommit(editor, () => p.classList.add("a"));
            editor.shared.domObserver.ignore(() => p.classList.add("b"));
            withCommit(editor, () => p.classList.add("c"));
            editor.shared.history.undo();
            expect(p.className).toBe("a b");
            editor.shared.domObserver.ignore(() => p.classList.remove("b"));
            editor.shared.history.redo();
            expect(p.className).toBe("a c");
        });
        test("no-op class removal should not be added to history", async () => {
            const { editor } = await setupEditor(`<p>test</p>`);
            /** @type {HTMLElement} */
            const p = editor.editable.querySelector("p");
            withCommit(editor, () => p.classList.add("a"));
            editor.shared.domObserver.ignore(() => p.classList.add("b"));
            withCommit(editor, () => p.classList.remove("b")); // no-op from a history perspective
            editor.shared.history.undo();
            expect(p.className).toBe("");
        });
        test("no-op class addition should not be added to history", async () => {
            const { editor } = await setupEditor(`<p class="a b">test</p>`);
            /** @type {HTMLElement} */
            const p = editor.editable.querySelector("p");
            withCommit(editor, () => p.classList.remove("a"));
            editor.shared.domObserver.ignore(() => p.classList.remove("b"));
            withCommit(editor, () => p.classList.add("b")); // no-op from a history perspective
            editor.shared.history.undo();
            expect(p.className).toBe("b a");
        });
        describe("fixClassListMutationsToEnsureNewMutations method", () => {
            test("should produce mutations in undo commit even with no class change", async () => {
                const { editor } = await setupEditor(`<p>test</p>`);
                /** @type {HTMLElement} */
                const p = editor.editable.querySelector("p");
                withCommit(editor, () => p.classList.add("a"));
                editor.shared.domObserver.ignore(() => p.classList.remove("a"));
                expect(p.className).toBe("");
                editor.shared.history.undo(); // mutation to be added to history: remove "a"
                expect(p.className).toBe("");
                editor.shared.history.redo();
                expect(p.className).toBe("a");
            });
            test("should add class 'x' to match oldValue's state", async () => {
                const { editor, plugins } = await setupEditor(`<p>test</p>`);
                const domObserverPlugin = plugins.get("domObserver");
                const p = editor.editable.querySelector("p");
                editor.shared.domReferenceMap.set(p, "testNodeId");
                const mutations = [
                    {
                        type: "classList",
                        nodeId: "testNodeId",
                        className: "x",
                        oldValue: true,
                        value: false,
                    },
                ];
                domObserverPlugin.fixClassListMutationsToEnsureNewMutations(mutations);
                expect(p).toHaveClass("x");
            });
            test("should not add class 'x' as state alread matches oldValue", async () => {
                const { editor, plugins } = await setupEditor(`<p>test</p>`);
                const domObserverPlugin = plugins.get("domObserver");
                const p = editor.editable.querySelector("p");
                editor.shared.domReferenceMap.set(p, "testNodeId");
                const mutations = [
                    {
                        type: "classList",
                        nodeId: "testNodeId",
                        className: "x",
                        oldValue: false,
                        value: true,
                    },
                ];
                domObserverPlugin.fixClassListMutationsToEnsureNewMutations(mutations);
                expect(p).not.toHaveClass("x");
            });
            test("should not add class 'x' as state alread matches first mutation's oldValue", async () => {
                const { editor, plugins } = await setupEditor(`<p>test</p>`);
                const domObserverPlugin = plugins.get("domObserver");
                const p = editor.editable.querySelector("p");
                editor.shared.domReferenceMap.set(p, "testNodeId");
                const mutations = [
                    {
                        type: "classList",
                        nodeId: "testNodeId",
                        className: "x",
                        oldValue: false,
                        value: true,
                    },
                    {
                        type: "classList",
                        nodeId: "testNodeId",
                        className: "x",
                        oldValue: true,
                        value: false,
                    },
                ];
                domObserverPlugin.fixClassListMutationsToEnsureNewMutations(mutations);
                expect(p).not.toHaveClass("x");
            });
        });
    });
    describe("attributes", () => {
        test("unobserved attribute mutations should not affect history", async () => {
            const { editor } = await setupEditor(`<p>test</p>`);
            /** @type {HTMLElement} */
            const p = editor.editable.querySelector("p");
            withCommit(editor, () => p.setAttribute("data-test", "a"));
            editor.shared.domObserver.ignore(() => p.setAttribute("data-test", "b"));
            withCommit(editor, () => p.setAttribute("data-test", "c"));
            editor.shared.history.undo();
            expect(p.getAttribute("data-test")).toBe("a");
        });
        test("multiple unobserved attribute mutations", async () => {
            const { editor } = await setupEditor(`<p>test</p>`);
            /** @type {HTMLElement} */
            const p = editor.editable.querySelector("p");
            withCommit(editor, () => p.setAttribute("data-test", "a"));
            editor.shared.domObserver.ignore(() => p.setAttribute("data-test", "b"));
            editor.shared.domObserver.ignore(() => p.setAttribute("data-test", "c"));
            withCommit(editor, () => p.setAttribute("data-test", "d"));
            editor.shared.history.undo();
            expect(p.getAttribute("data-test")).toBe("a");
        });
        test("setting an attribute as first observed commit", async () => {
            const { editor } = await setupEditor(`<p>test</p>`);
            /** @type {HTMLElement} */
            const p = editor.editable.querySelector("p");
            editor.shared.domObserver.ignore(() => p.setAttribute("data-test", "a"));
            withCommit(editor, () => p.setAttribute("data-test", "b"));
            editor.shared.history.undo();
            expect(p.getAttribute("data-test")).toBe(null);
        });
        test("attribute with no value", async () => {
            const { editor } = await setupEditor(`<p>test</p>`);
            /** @type {HTMLElement} */
            const p = editor.editable.querySelector("p");
            withCommit(editor, () => p.setAttribute("data-test", ""));
            editor.shared.domObserver.ignore(() => p.setAttribute("data-test", "a"));
            withCommit(editor, () => p.setAttribute("data-test", "b"));
            editor.shared.history.undo();
            expect(p.getAttribute("data-test")).toBe("");
        });
        test("no-op attribute change should not be added to history", async () => {
            const { editor } = await setupEditor(`<p data-test="a">test</p>`);
            /** @type {HTMLElement} */
            const p = editor.editable.querySelector("p");
            withCommit(editor, () => p.setAttribute("data-test", "b"));
            editor.shared.domObserver.ignore(() => p.setAttribute("data-test", "c"));
            withCommit(editor, () => p.setAttribute("data-test", "b")); // no-op from a history perspective
            editor.shared.history.undo();
            expect(p.getAttribute("data-test")).toBe("a");
        });
        test("should produce a undo commit even with no attribute change", async () => {
            const { editor } = await setupEditor(`<p data-test="a">test</p>`);
            /** @type {HTMLElement} */
            const p = editor.editable.querySelector("p");
            withCommit(editor, () => p.setAttribute("data-test", "b"));
            editor.shared.domObserver.ignore(() => p.setAttribute("data-test", "a"));
            editor.shared.history.undo(); // mutation to be added to history: set "data-test" to "a"
            expect(p.getAttribute("data-test")).toBe("a");
            editor.shared.history.redo();
            expect(p.getAttribute("data-test")).toBe("b");
        });
    });
    describe("character data", () => {
        test("unobserved character data mutations should not affect history", async () => {
            const { editor } = await setupEditor(`<p>test</p>`);
            /** @type {HTMLElement} */
            const textNode = editor.editable.querySelector("p").firstChild;
            withCommit(editor, () => (textNode.textContent = "a"));
            await ensureDistinctHistoryCommit();
            editor.shared.domObserver.ignore(() => (textNode.textContent = "b"));
            withCommit(editor, () => (textNode.textContent = "c"));
            editor.shared.history.undo();
            expect(textNode.textContent).toBe("a");
        });
    });

    describe("childList", () => {
        test("unobserved childList mutations should not affect history", async () => {
            const { editor } = await setupEditor(`<p><span></span></p>`);
            /** @type {HTMLElement} */
            const parent = editor.editable.querySelector("p span");
            const childA = editor.document.createElement("span");
            const childB = editor.document.createElement("span");
            withCommit(editor, () => parent.append(childA));
            editor.shared.domObserver.ignore(() => parent.append(childB));
            withCommit(editor, () => parent.replaceChildren());
            editor.shared.history.undo();
            const childNodes = [...parent.childNodes];
            expect(childNodes.length).toBe(1);
            expect(childNodes[0]).toBe(childA);
        });
        test("node addition to unobserved node is also unobserved", async () => {
            const { editor } = await setupEditor(`<p><span></span></p>`);
            /** @type {HTMLElement} */
            const parent = editor.editable.querySelector("p span");
            const nodeA = editor.document.createElement("span");
            withCommit(editor, () => parent.append(nodeA));
            const nodeB = editor.document.createElement("span");
            // B is an unobserved node
            editor.shared.domObserver.ignore(() => nodeA.append(nodeB));
            const nodeC = editor.document.createElement("span");
            // addition of C to B should not be observed, thus empty commit
            withCommit(editor, () => nodeB.append(nodeC));
            editor.shared.history.undo();
            // addition of A is reverted
            expect(nodeA.parentNode).toBe(null);
        });
        test("node addition to descendant of unobserved node is not observed", async () => {
            const { editor } = await setupEditor(`<p></p>`);
            const p = editor.editable.querySelector("p");
            const nodeA = editor.document.createElement("span");
            const nodeB = editor.document.createElement("span");
            nodeA.append(nodeB);
            editor.shared.domObserver.ignore(() => p.append(nodeA));
            const nodeC = editor.document.createElement("span");
            withCommit(editor, () => nodeB.append(nodeC)); // should be an empty commit
            expect(editor.shared.history.getCommits().length).toBe(1);
        });
    });

    describe("snapshot commit", () => {
        test("unobserved nodes should be ignored in snapshot commit", async () => {
            const { editor, plugins } = await setupEditor(`<p>p1</p>`);
            const p1 = editor.editable.querySelector("p");
            // Insert unobserved node as direct child of editable
            const p2 = editor.document.createElement("p");
            p2.textContent = "p2";
            editor.shared.domObserver.ignore(() => editor.editable.append(p2));
            expect(getContent(editor.editable)).toBe("<p>p1</p><p>p2</p>");
            // Only p1 should be present in the snapshot commit
            const snapshotCommit = editor.shared.history.createSnapshotCommit();
            expect(snapshotCommit.changes.mutations.length).toBe(1);
            const childNodeId = snapshotCommit.changes.mutations[0].nodeId;
            const domReferenceMapPlugin = plugins.get("domReferenceMap");
            expect(domReferenceMapPlugin.getNodeById(childNodeId)).toBe(p1);
        });
        test("unobserved nodes should be ignored in snapshot commit (2)", async () => {
            const { editor } = await setupEditor(`<p>test</p>`);
            const p = editor.editable.querySelector("p");
            // Insert unobserved node as child of p (thus, not direct child of editable)
            const span = editor.document.createElement("span");
            span.textContent = "unobserved";
            editor.shared.domObserver.ignore(() => p.append(span));
            expect(getContent(editor.editable)).toBe("<p>test<span>unobserved</span></p>");
            // Only p and its text node should be present in the snapshot commit
            const snapshotCommit = editor.shared.history.createSnapshotCommit();
            expect(snapshotCommit.changes.mutations.length).toBe(1);
            const serializedNode = snapshotCommit.changes.mutations[0].serializedNode;
            expect(serializedNode.tagName).toBe("P");
            const pChildren = serializedNode.children;
            expect(pChildren.length).toBe(1);
            expect(pChildren[0].nodeType).toBe(Node.TEXT_NODE);
            expect(pChildren[0].textValue).toBe("test");
        });
    });
});

describe("serialization", () => {
    test("node serialization should not duplicate nodes", async () => {
        const { editor, el, plugins } = await setupEditor("<p>hello</p>");
        const p = el.querySelector("p");
        const textNode = p.firstChild;
        // Mutation: add strong to p
        const strong = editor.document.createElement("strong");
        p.append(strong);
        // Mutation: remove textNode
        textNode.remove();
        // Mutation: add textNode to strong
        strong.append(textNode);

        await microTick();

        const domObserverPlugin = plugins.get("domObserver");
        const mutations = domObserverPlugin.mutations;
        const domReferenceMapPlugin = plugins.get("domReferenceMap");
        const idToNode = (id) => domReferenceMapPlugin.getNodeById(id);

        expect(mutations.length).toBe(3);

        // Serialized node should not have textNode as child, even though it
        // current has it as child (otherwise it would duplicate it on unserialization)
        let { nodeId, children } = mutations[0].serializedNode;
        expect(idToNode(nodeId)).toBe(strong);
        expect(children.length).toBe(0);

        // 2nd and 3rd mutations: textNode is moved into strong
        ({ nodeId } = mutations[1].serializedNode);
        expect(idToNode(nodeId)).toBe(textNode);
        ({ nodeId } = mutations[2].serializedNode);
        expect(idToNode(nodeId)).toBe(textNode);
    });

    test("serialized node should have the childlist as it was at mutation time", async () => {
        const { editor, plugins } = await setupEditor(`<p><br></p>`);
        const p = editor.editable.querySelector("p");
        const [a, b, c, d] = ["a", "b", "c", "d"].map((name) => {
            const span = editor.document.createElement("span");
            span.className = name;
            return span;
        });
        // A is added with no children.
        p.append(a);

        // B is added having C as child.
        b.append(c); // B is not yet observed
        a.append(b); // B - C is added to A

        // D is added to A with no children.
        a.append(d);

        // C is moved from B to D (creates 2 records: removal and addition).
        d.append(c);

        await microTick();

        const domObserverPlugin = plugins.get("domObserver");
        const domReferenceMapPlugin = plugins.get("domReferenceMap");
        const mutations = domObserverPlugin.mutations;
        const idToNode = (id) => domReferenceMapPlugin.getNodeById(id);

        expect(mutations.length).toBe(5);

        // Serialized node A should not have children, even though it currently
        // has B and D as children.
        let { nodeId, children } = mutations[0].serializedNode;
        expect(idToNode(nodeId)).toBe(a);
        expect(children.length).toBe(0);

        // Serialized node B should have C as child, even though it currently
        // has no children
        ({ nodeId, children } = mutations[1].serializedNode);
        expect(idToNode(nodeId)).toBe(b);
        expect(children.length).toBe(1);
        expect(idToNode(children[0].nodeId)).toBe(c);

        // Serialized node D should not have children, even though it currently
        // has C as child.
        ({ nodeId, children } = mutations[2].serializedNode);
        expect(idToNode(nodeId)).toBe(d);
        expect(children.length).toBe(0);

        // Serialized node C should have no children
        ({ nodeId, children } = mutations[3].serializedNode);
        expect(idToNode(nodeId)).toBe(c);
        expect(children.length).toBe(0);

        ({ nodeId, children } = mutations[4].serializedNode);
        expect(idToNode(nodeId)).toBe(c);
        expect(children.length).toBe(0);
    });

    test("unserialization of text node should not duplicate an existing one", async () => {
        const { el, editor, plugins } = await setupEditor(`<p><br></p>`);
        const domReferenceMapPlugin = plugins.get("domReferenceMap");
        const p = el.querySelector("p");
        const textNode = editor.document.createTextNode("test");
        p.prepend(textNode);
        editor.shared.history.commit();
        const serializedNode = domReferenceMapPlugin.serializeTree(nodeToTree(textNode));
        const unserializedTextNode = domReferenceMapPlugin.unserializeNode(serializedNode);
        expect(unserializedTextNode).toBe(textNode);
    });
});

describe("mutations order", () => {
    test("should revert mutations in the correct order", async () => {
        const { el, editor } = await setupEditor(`<p>[]<br></p>`);
        const p = el.querySelector("p");
        p.replaceChildren(editor.document.createTextNode("a"), editor.document.createTextNode("b"));
        editor.shared.history.commit();
        await ensureDistinctHistoryCommit();
        expect(getContent(el)).toBe(`<p>[]ab</p>`);
        p.replaceChildren();
        editor.shared.history.commit();
        editor.shared.history.undo();
        expect(getContent(el)).toBe(`<p>[]ab</p>`);
    });
});

describe("grouped undo/redo", () => {
    test("should undo, then redo all changes on common text node", async () => {
        const { editor, el } = await setupEditor("<p>[]</p>");
        freezeTime();
        await insertText(editor, "abc");
        const abc = getContent(el);
        await splitBlock(editor);
        const abc_ = getContent(el);
        await insertText(editor, "def");
        const abc_def = getContent(el);
        await splitBlock(editor);
        const abc_def_ = getContent(el);
        await insertText(editor, "ghi");
        const abc_def_ghi = getContent(el);
        await splitBlock(editor);
        const abc_def_ghi_ = getContent(el);
        await expectElementCount("p", 4);
        expect(abc_def_ghi_).toBe(
            `<p>abc</p><p>def</p><p>ghi</p><p o-we-hint-text='Type "/" for commands' class="o-we-hint">[]<br></p>`
        );
        await undo(editor);
        expect(getContent(el)).toBe(abc_def_ghi);
        await undo(editor);
        expect(getContent(el)).toBe(abc_def_);
        await undo(editor);
        expect(getContent(el)).toBe(abc_def);
        await undo(editor);
        expect(getContent(el)).toBe(abc_);
        await undo(editor);
        expect(getContent(el)).toBe(abc);
        await redo(editor);
        expect(getContent(el)).toBe(abc_);
        await redo(editor);
        expect(getContent(el)).toBe(abc_def);
        await redo(editor);
        expect(getContent(el)).toBe(abc_def_);
        await redo(editor);
        expect(getContent(el)).toBe(abc_def_ghi);
        await redo(editor);
        expect(getContent(el)).toBe(abc_def_ghi_);
    });
});

describe("normalization on undo/redo", () => {
    test("should not grow the commits during undo and redo", async () => {
        const { el, editor } = await setupEditor('<p><a href="#">link</a>[]b</p>');
        await insertText(editor, "a");
        // An undo/redo commit is the reverse of the commit it relates to, so
        // it must hold the same number of mutations.
        const expectSameSizeAsRelatedCommit = () => {
            const commits = editor.shared.history.getCommits();
            const { headers, changes } = commits.at(-1);
            const relatedCommit = commits.findLast(({ id }) => id === headers.related_commit_id);
            expect(changes.mutations).toHaveLength(relatedCommit.changes.mutations.length);
        };
        undo(editor);
        expectSameSizeAsRelatedCommit();
        redo(editor);
        expectSameSizeAsRelatedCommit();
        undo(editor);
        expectSameSizeAsRelatedCommit();
        redo(editor);
        expectSameSizeAsRelatedCommit();
        undo(editor);
        expectSameSizeAsRelatedCommit();
        redo(editor);
        expectSameSizeAsRelatedCommit();
        expect(getContent(el)).toBe('<p>\ufeff<a href="#">\ufefflink\ufeff</a>\ufeffa[]b</p>');
    });
});
