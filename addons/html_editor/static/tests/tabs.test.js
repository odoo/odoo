import { describe, expect, test } from "@odoo/hoot";
import { setupEditor, testEditor } from "./_helpers/editor";
import { TAB_WIDTH, getCharWidth, getIndentWidth, oeTab, testTabulation } from "./_helpers/tabs";
import {
    deleteBackward,
    deleteForward,
    insertText,
    keydownShiftTab,
    keydownTab,
} from "./_helpers/user_actions";

describe("insert tabulation", () => {
    test.tags("desktop");
    test("should insert a tab character", async () => {
        const expectedTabWidth = TAB_WIDTH - getCharWidth("p", "a");
        await testTabulation({
            contentBefore: `<p>a[]b</p>`,
            stepFunction: keydownTab,
            contentAfterEdit: `<p>a${oeTab(expectedTabWidth, false)}[]b</p>`,
            contentAfter: `<p>a${oeTab(expectedTabWidth)}[]b</p>`,
        });
    });

    test("should keep selection and insert a tab character at the beginning of the paragraph", async () => {
        await testTabulation({
            contentBefore: `<p>a[xxx]b</p>`,
            stepFunction: keydownTab,
            contentAfterEdit: `<p>${oeTab(TAB_WIDTH, false)}a[xxx]b</p>`,
            contentAfter: `<p>${oeTab(TAB_WIDTH)}a[xxx]b</p>`,
        });
    });

    test("should keep selection and insert a tab character at the beginning of the lines", async () => {
        await testTabulation({
            contentBefore: `<p>a<br>b<br>[x<br>x<br>x]c<br>d<br>e</p>`,
            stepFunction: keydownTab,
            contentAfterEdit:
                `<p>a<br>b</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}[x</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}x</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}x]c</p>` +
                `<p>d<br>e</p>`,
            contentAfter:
                `<p>a<br>b</p>` +
                `<p>${oeTab(TAB_WIDTH)}[x</p>` +
                `<p>${oeTab(TAB_WIDTH)}x</p>` +
                `<p>${oeTab(TAB_WIDTH)}x]c</p>` +
                `<p>d<br>e</p>`,
        });
    });

    test("should keep selection and insert a tab character at the beginning of the lines (reversed selection)", async () => {
        await testTabulation({
            contentBefore: `<p>a<br>b<br>]x<br>x<br>x[c<br>d<br>e</p>`,
            stepFunction: keydownTab,
            contentAfterEdit:
                `<p>a<br>b</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}]x</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}x</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}x[c</p>` +
                `<p>d<br>e</p>`,
            contentAfter:
                `<p>a<br>b</p>` +
                `<p>${oeTab(TAB_WIDTH)}]x</p>` +
                `<p>${oeTab(TAB_WIDTH)}x</p>` +
                `<p>${oeTab(TAB_WIDTH)}x[c</p>` +
                `<p>d<br>e</p>`,
        });
    });

    test.tags("desktop");
    test("should insert two tab characters", async () => {
        const expectedTabWidth = TAB_WIDTH - getCharWidth("p", "a");
        await testTabulation({
            contentBefore: `<p>a[]b</p>`,
            stepFunction: async (editor) => {
                await keydownTab(editor);
                await keydownTab(editor);
            },
            contentAfterEdit: `<p>a${oeTab(expectedTabWidth, false)}${oeTab(
                TAB_WIDTH,
                false
            )}[]b</p>`,
            contentAfter: `<p>a${oeTab(expectedTabWidth)}${oeTab(TAB_WIDTH)}[]b</p>`,
        });
    });

    test.tags("desktop");
    test("should insert two tab characters with one char between them", async () => {
        const expectedTabWidth = TAB_WIDTH - getCharWidth("p", "a");
        await testTabulation({
            contentBefore: `<p>a[]b</p>`,
            stepFunction: async (editor) => {
                await keydownTab(editor);
                await insertText(editor, "a");
                await keydownTab(editor);
            },
            contentAfterEdit: `<p>a${oeTab(expectedTabWidth, false)}a${oeTab(
                expectedTabWidth,
                false
            )}[]b</p>`,
            contentAfter: `<p>a${oeTab(expectedTabWidth)}a${oeTab(expectedTabWidth)}[]b</p>`,
        });
    });

    test("tab should not be colored when inserting tab at the beginning of a text having background color", async () => {
        await testTabulation({
            contentBefore: `<p><font style="background-color: rgb(255,255,0);">[]ab</font></p>`,
            stepFunction: keydownTab,
            contentAfterEdit: `<p>${oeTab(
                TAB_WIDTH,
                false
            )}<font style="background-color: rgb(255,255,0);">[]ab</font></p>`,
            contentAfter: `<p>${oeTab(
                TAB_WIDTH
            )}<font style="background-color: rgb(255,255,0);">[]ab</font></p>`,
        });
    });

    test("tab should not be colored when inserting tab at the beginning of a text having background color (2)", async () => {
        await testTabulation({
            contentBefore: `<p><font style="background-color: rgb(255,255,0);">\u200B[]</font></p>`,
            stepFunction: keydownTab,
            contentAfterEdit: `<p>${oeTab(
                TAB_WIDTH,
                false
            )}<font style="background-color: rgb(255,255,0);">\u200B[]</font></p>`,
            contentAfter: `<p>${oeTab(
                TAB_WIDTH
            )}<font style="background-color: rgb(255,255,0);">\u200B[]</font></p>`,
        });
    });

    test("tabs should not be colored when inserting multiple tabs at the beginning of a text having background color", async () => {
        await testTabulation({
            contentBefore: `<p><font style="background-color: rgb(255,255,0);">[]ab</font></p>`,
            stepFunction: async (editor) => {
                await keydownTab(editor);
                await keydownTab(editor);
            },
            contentAfterEdit: `<p>${oeTab(TAB_WIDTH, false)}${oeTab(
                TAB_WIDTH,
                false
            )}<font style="background-color: rgb(255,255,0);">[]ab</font></p>`,
            contentAfter: `<p>${oeTab(TAB_WIDTH)}${oeTab(
                TAB_WIDTH
            )}<font style="background-color: rgb(255,255,0);">[]ab</font></p>`,
        });
    });

    test.tags("desktop");
    test("tab should be colored when inserting a tab in the middle of text having background color", async () => {
        const expectedTabWidth = TAB_WIDTH - getCharWidth("p", "a");
        await testTabulation({
            contentBefore: `<p><font style="background-color: rgb(255,255,0);">a[]b</font></p>`,
            stepFunction: keydownTab,
            contentAfterEdit: `<p><font style="background-color: rgb(255,255,0);">a${oeTab(
                expectedTabWidth,
                false
            )}[]b</font></p>`,
            contentAfter: `<p><font style="background-color: rgb(255,255,0);">a${oeTab(
                expectedTabWidth
            )}[]b</font></p>`,
        });
    });

    test.tags("desktop");
    test("tab should be colored when inserting a tab in the middle of text having background color (2)", async () => {
        const expectedTabWidth = TAB_WIDTH - (getCharWidth("p", "a") + getCharWidth("p", "b"));
        await testTabulation({
            contentBefore: `<p><font style="background-color: rgb(255,255,0);">ab<strong>[]cd</strong></font></p>`,
            stepFunction: keydownTab,
            contentAfterEdit: `<p><font style="background-color: rgb(255,255,0);">ab${oeTab(
                expectedTabWidth,
                false
            )}<strong>[]cd</strong></font></p>`,
            contentAfter: `<p><font style="background-color: rgb(255,255,0);">ab${oeTab(
                expectedTabWidth
            )}<strong>[]cd</strong></font></p>`,
        });
    });

    test.tags("desktop");
    test("tab should be colored when inserting a tab in the end of text having background color", async () => {
        const expectedTabWidth = TAB_WIDTH - (getCharWidth("p", "a") + getCharWidth("p", "b"));
        await testTabulation({
            contentBefore: `<p><font style="background-color: rgb(255,255,0);">ab[]</font></p>`,
            stepFunction: keydownTab,
            contentAfterEdit: `<p><font style="background-color: rgb(255,255,0);">ab${oeTab(
                expectedTabWidth,
                false
            )}[]</font></p>`,
            contentAfter: `<p><font style="background-color: rgb(255,255,0);">ab${oeTab(
                expectedTabWidth
            )}[]</font></p>`,
        });
    });

    test("should insert tab characters at the beginning of two separate paragraphs", async () => {
        await testTabulation({
            contentBefore: `<p>a[b</p>` + `<p>c]d</p>`,
            stepFunction: keydownTab,
            contentAfterEdit:
                `<p>${oeTab(TAB_WIDTH, false)}a[b</p>` + `<p>${oeTab(TAB_WIDTH, false)}c]d</p>`,
            contentAfter: `<p>${oeTab(TAB_WIDTH)}a[b</p>` + `<p>${oeTab(TAB_WIDTH)}c]d</p>`,
        });
    });

    test("should insert tab characters at the beginning of four lines over two separate paragraphs", async () => {
        await testTabulation({
            contentBefore: `<p>a[b<br>c</p>` + `<p>d<br>e]f</p>`,
            stepFunction: keydownTab,
            contentAfterEdit:
                `<p>${oeTab(TAB_WIDTH, false)}a[b</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}c</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}d</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}e]f</p>`,
            contentAfter:
                `<p>${oeTab(TAB_WIDTH)}a[b</p>` +
                `<p>${oeTab(TAB_WIDTH)}c</p>` +
                `<p>${oeTab(TAB_WIDTH)}d</p>` +
                `<p>${oeTab(TAB_WIDTH)}e]f</p>`,
        });
    });

    test("should insert tab characters at the beginning of four lines over two separate paragraphs (reversed selection)", async () => {
        await testTabulation({
            contentBefore: `<p>a]b<br>c</p>` + `<p>d<br>e[f</p>`,
            stepFunction: keydownTab,
            contentAfterEdit:
                `<p>${oeTab(TAB_WIDTH, false)}a]b</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}c</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}d</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}e[f</p>`,
            contentAfter:
                `<p>${oeTab(TAB_WIDTH)}a]b</p>` +
                `<p>${oeTab(TAB_WIDTH)}c</p>` +
                `<p>${oeTab(TAB_WIDTH)}d</p>` +
                `<p>${oeTab(TAB_WIDTH)}e[f</p>`,
        });
    });

    test("should insert tab characters at the beginning of two separate indented paragraphs", async () => {
        await testTabulation({
            contentBefore: `<p>${oeTab()}a[b</p>` + `<p>${oeTab()}c]d</p>`,
            // @todo: add contentBeforeEdit in some test cases to test the addition
            // of the contenteditable="false" attribute by setup.
            stepFunction: keydownTab,
            contentAfterEdit:
                `<p>${oeTab(TAB_WIDTH, false)}${oeTab(TAB_WIDTH, false)}a[b</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}${oeTab(TAB_WIDTH, false)}c]d</p>`,
            contentAfter:
                `<p>${oeTab(TAB_WIDTH)}${oeTab(TAB_WIDTH)}a[b</p>` +
                `<p>${oeTab(TAB_WIDTH)}${oeTab(TAB_WIDTH)}c]d</p>`,
        });
    });

    test("should insert tab characters at the beginning of two separate paragraphs (one indented, the other not) (1)", async () => {
        await testTabulation({
            contentBefore: `<p>${oeTab()}a[b</p>` + `<p>c]d</p>`,
            stepFunction: keydownTab,
            contentAfterEdit:
                `<p>${oeTab(TAB_WIDTH, false)}${oeTab(TAB_WIDTH, false)}a[b</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}c]d</p>`,
            contentAfter:
                `<p>${oeTab(TAB_WIDTH)}${oeTab(TAB_WIDTH)}a[b</p>` +
                `<p>${oeTab(TAB_WIDTH)}c]d</p>`,
        });
    });

    test("should insert tab characters at the beginning of two separate paragraphs (one indented, the other not) (2)", async () => {
        await testTabulation({
            contentBefore: `<p>a[b</p>` + `<p>${oeTab()}c]d</p>`,
            stepFunction: keydownTab,
            contentAfterEdit:
                `<p>${oeTab(TAB_WIDTH, false)}a[b</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}${oeTab(TAB_WIDTH, false)}c]d</p>`,
            contentAfter:
                `<p>${oeTab(TAB_WIDTH)}a[b</p>` +
                `<p>${oeTab(TAB_WIDTH)}${oeTab(TAB_WIDTH)}c]d</p>`,
        });
    });

    test("should insert tab characters at the beginning of two separate paragraphs (one indented, the other not), with line breaks", async () => {
        await testTabulation({
            contentBefore: `<p>${oeTab()}a[b<br>c</p>` + `<p>d<br>e]f</p>`,
            stepFunction: keydownTab,
            contentAfterEdit:
                `<p>${oeTab(TAB_WIDTH, false)}${oeTab(TAB_WIDTH, false)}a[b</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}c</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}d</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}e]f</p>`,
            contentAfter:
                `<p>${oeTab(TAB_WIDTH)}${oeTab(TAB_WIDTH)}a[b</p>` +
                `<p>${oeTab(TAB_WIDTH)}c</p>` +
                `<p>${oeTab(TAB_WIDTH)}d</p>` +
                `<p>${oeTab(TAB_WIDTH)}e]f</p>`,
        });
        await testTabulation({
            contentBefore: `<p>a[b<br>c</p>` + `<p>${oeTab()}d<br>e]f</p>`,
            stepFunction: keydownTab,
            contentAfterEdit:
                `<p>${oeTab(TAB_WIDTH, false)}a[b</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}c</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}${oeTab(TAB_WIDTH, false)}d</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}e]f</p>`,
            contentAfter:
                `<p>${oeTab(TAB_WIDTH)}a[b</p>` +
                `<p>${oeTab(TAB_WIDTH)}c</p>` +
                `<p>${oeTab(TAB_WIDTH)}${oeTab(TAB_WIDTH)}d</p>` +
                `<p>${oeTab(TAB_WIDTH)}e]f</p>`,
        });
    });

    test("should insert tab characters at the beginning of two separate paragraphs (one indented, the other not), with line breaks (reversed selection)", async () => {
        await testTabulation({
            contentBefore: `<p>${oeTab()}a]b<br>c</p>` + `<p>d<br>e[f</p>`,
            stepFunction: keydownTab,
            contentAfterEdit:
                `<p>${oeTab(TAB_WIDTH, false)}${oeTab(TAB_WIDTH, false)}a]b</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}c</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}d</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}e[f</p>`,
            contentAfter:
                `<p>${oeTab(TAB_WIDTH)}${oeTab(TAB_WIDTH)}a]b</p>` +
                `<p>${oeTab(TAB_WIDTH)}c</p>` +
                `<p>${oeTab(TAB_WIDTH)}d</p>` +
                `<p>${oeTab(TAB_WIDTH)}e[f</p>`,
        });
        await testTabulation({
            contentBefore: `<p>a]b<br>c</p>` + `<p>${oeTab()}d<br>e[f</p>`,
            stepFunction: keydownTab,
            contentAfterEdit:
                `<p>${oeTab(TAB_WIDTH, false)}a]b</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}c</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}${oeTab(TAB_WIDTH, false)}d</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}e[f</p>`,
            contentAfter:
                `<p>${oeTab(TAB_WIDTH)}a]b</p>` +
                `<p>${oeTab(TAB_WIDTH)}c</p>` +
                `<p>${oeTab(TAB_WIDTH)}${oeTab(TAB_WIDTH)}d</p>` +
                `<p>${oeTab(TAB_WIDTH)}e[f</p>`,
        });
    });

    test("should insert tab characters at the beginning of two separate paragraphs with tabs in them", async () => {
        const tabAfterA = TAB_WIDTH - getCharWidth("p", "a");
        const tabAfterB = TAB_WIDTH - getCharWidth("p", "b");
        const tabAfterC = TAB_WIDTH - getCharWidth("p", "c");
        const tabAfterD = TAB_WIDTH - getCharWidth("p", "d");

        await testTabulation({
            contentBefore:
                `<p>${oeTab()}a[${oeTab()}b${oeTab()}</p>` + `<p>c${oeTab()}]d${oeTab()}</p>`,
            stepFunction: keydownTab,
            contentAfter:
                `<p>${oeTab(TAB_WIDTH)}${oeTab(TAB_WIDTH)}a[${oeTab(tabAfterA)}b${oeTab(
                    tabAfterB
                )}</p>` + `<p>${oeTab(TAB_WIDTH)}c${oeTab(tabAfterC)}]d${oeTab(tabAfterD)}</p>`,
        });
    });

    test("should insert tab characters at the beginning of two separate paragraphs with tabs in them, with line breaks", async () => {
        const tabAfterA = TAB_WIDTH - getCharWidth("p", "a");
        const tabAfterB = TAB_WIDTH - getCharWidth("p", "b");
        const tabAfterC = TAB_WIDTH - getCharWidth("p", "c");
        const tabAfterD = TAB_WIDTH - getCharWidth("p", "d");

        await testTabulation({
            contentBefore:
                `<p>${oeTab()}a[${oeTab()}<br>b${oeTab()}</p>` +
                `<p>c${oeTab()}<br>]d${oeTab()}</p>`,
            stepFunction: keydownTab,
            contentAfter:
                `<p>${oeTab(TAB_WIDTH)}${oeTab(TAB_WIDTH)}a[${oeTab(tabAfterA)}</p>` +
                `<p>${oeTab(TAB_WIDTH)}b${oeTab(tabAfterB)}</p>` +
                `<p>${oeTab(TAB_WIDTH)}c${oeTab(tabAfterC)}</p>` +
                `<p>${oeTab(TAB_WIDTH)}]d${oeTab(tabAfterD)}</p>`,
        });
    });

    test("should insert tab characters at the beginning of two separate paragraphs with tabs in them, with line breaks (reversed selection)", async () => {
        const tabAfterA = TAB_WIDTH - getCharWidth("p", "a");
        const tabAfterB = TAB_WIDTH - getCharWidth("p", "b");
        const tabAfterC = TAB_WIDTH - getCharWidth("p", "c");
        const tabAfterD = TAB_WIDTH - getCharWidth("p", "d");

        await testTabulation({
            contentBefore:
                `<p>${oeTab()}a]${oeTab()}<br>b${oeTab()}</p>` +
                `<p>c${oeTab()}<br>[d${oeTab()}</p>`,
            stepFunction: keydownTab,
            contentAfter:
                `<p>${oeTab(TAB_WIDTH)}${oeTab(TAB_WIDTH)}a]${oeTab(tabAfterA)}</p>` +
                `<p>${oeTab(TAB_WIDTH)}b${oeTab(tabAfterB)}</p>` +
                `<p>${oeTab(TAB_WIDTH)}c${oeTab(tabAfterC)}</p>` +
                `<p>${oeTab(TAB_WIDTH)}[d${oeTab(tabAfterD)}</p>`,
        });
    });

    test("should insert tab characters at the beginning of three separate blocks", async () => {
        const tabInBlockquote = TAB_WIDTH - getIndentWidth("blockquote");

        await testTabulation({
            contentBefore:
                `<p>xxx</p>` +
                `<p>a[b</p>` +
                `<h1>cd</h1>` +
                `<blockquote>e]f</blockquote>` +
                `<h4>zzz</h4>`,
            stepFunction: keydownTab,
            contentAfterEdit:
                `<p>xxx</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}a[b</p>` +
                `<h1>${oeTab(TAB_WIDTH, false)}cd</h1>` +
                `<blockquote>${oeTab(tabInBlockquote, false)}e]f</blockquote>` +
                `<h4>zzz</h4>`,
            contentAfter:
                `<p>xxx</p>` +
                `<p>${oeTab(TAB_WIDTH)}a[b</p>` +
                `<h1>${oeTab(TAB_WIDTH)}cd</h1>` +
                `<blockquote>${oeTab(tabInBlockquote)}e]f</blockquote>` +
                `<h4>zzz</h4>`,
        });
    });

    test("should insert tab characters at the beginning of three separate blocks, with line breaks", async () => {
        const tabInBlockquote = TAB_WIDTH - getIndentWidth("blockquote");

        await testTabulation({
            contentBefore:
                `<p>xxx</p>` +
                `<p>a[b<br>c</p>` +
                `<h1>d<br>e</h1>` +
                `<blockquote>f]<br>g</blockquote>` +
                `<h4>zzz</h4>`,
            stepFunction: keydownTab,
            contentAfterEdit:
                `<p>xxx</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}a[b</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}c</p>` +
                `<h1>${oeTab(TAB_WIDTH, false)}d</h1>` +
                `<h1>${oeTab(TAB_WIDTH, false)}e</h1>` +
                `<blockquote>${oeTab(tabInBlockquote, false)}f]</blockquote>` +
                `<blockquote>g</blockquote>` +
                `<h4>zzz</h4>`,
            contentAfter:
                `<p>xxx</p>` +
                `<p>${oeTab(TAB_WIDTH)}a[b</p>` +
                `<p>${oeTab(TAB_WIDTH)}c</p>` +
                `<h1>${oeTab(TAB_WIDTH)}d</h1>` +
                `<h1>${oeTab(TAB_WIDTH)}e</h1>` +
                `<blockquote>${oeTab(tabInBlockquote)}f]</blockquote>` +
                `<blockquote>g</blockquote>` +
                `<h4>zzz</h4>`,
        });
    });

    test("should insert tab characters at the beginning of three separate blocks, with line breaks (reversed selection)", async () => {
        const tabInBlockquote = TAB_WIDTH - getIndentWidth("blockquote");

        await testTabulation({
            contentBefore:
                `<p>xxx</p>` +
                `<p>a]b<br>c</p>` +
                `<h1>d<br>e</h1>` +
                `<blockquote>f[<br>g</blockquote>` +
                `<h4>zzz</h4>`,
            stepFunction: keydownTab,
            contentAfterEdit:
                `<p>xxx</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}a]b</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}c</p>` +
                `<h1>${oeTab(TAB_WIDTH, false)}d</h1>` +
                `<h1>${oeTab(TAB_WIDTH, false)}e</h1>` +
                `<blockquote>${oeTab(tabInBlockquote, false)}f[</blockquote>` +
                `<blockquote>g</blockquote>` +
                `<h4>zzz</h4>`,
            contentAfter:
                `<p>xxx</p>` +
                `<p>${oeTab(TAB_WIDTH)}a]b</p>` +
                `<p>${oeTab(TAB_WIDTH)}c</p>` +
                `<h1>${oeTab(TAB_WIDTH)}d</h1>` +
                `<h1>${oeTab(TAB_WIDTH)}e</h1>` +
                `<blockquote>${oeTab(tabInBlockquote)}f[</blockquote>` +
                `<blockquote>g</blockquote>` +
                `<h4>zzz</h4>`,
        });
    });

    test("should insert tab characters at the beginning of three separate indented blocks", async () => {
        const tabInBlockquote = TAB_WIDTH - getIndentWidth("blockquote");

        await testTabulation({
            contentBefore:
                `<p>${oeTab()}xxx</p>` +
                `<p>${oeTab()}a[b</p>` +
                `<h1>${oeTab()}cd</h1>` +
                `<blockquote>${oeTab()}e]f</blockquote>` +
                `<h4>${oeTab()}zzz</h4>`,
            stepFunction: keydownTab,
            contentAfterEdit:
                `<p>${oeTab(TAB_WIDTH, false)}xxx</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}${oeTab(TAB_WIDTH, false)}a[b</p>` +
                `<h1>${oeTab(TAB_WIDTH, false)}${oeTab(TAB_WIDTH, false)}cd</h1>` +
                `<blockquote>${oeTab(tabInBlockquote, false)}${oeTab(
                    TAB_WIDTH,
                    false
                )}e]f</blockquote>` +
                `<h4>${oeTab(TAB_WIDTH, false)}zzz</h4>`,
            contentAfter:
                `<p>${oeTab(TAB_WIDTH)}xxx</p>` +
                `<p>${oeTab(TAB_WIDTH)}${oeTab(TAB_WIDTH)}a[b</p>` +
                `<h1>${oeTab(TAB_WIDTH)}${oeTab(TAB_WIDTH)}cd</h1>` +
                `<blockquote>${oeTab(tabInBlockquote)}${oeTab(TAB_WIDTH)}e]f</blockquote>` +
                `<h4>${oeTab(TAB_WIDTH)}zzz</h4>`,
        });
    });

    test("should insert tab characters at the beginning of three separate indented blocks, with line breaks", async () => {
        const tabInBlockquote = TAB_WIDTH - getIndentWidth("blockquote");

        await testTabulation({
            contentBefore:
                `<p>${oeTab()}xxx</p>` +
                `<p>${oeTab()}a[b<br>c</p>` +
                `<h1>${oeTab()}d<br>e</h1>` +
                `<blockquote>${oeTab()}f]<br>g</blockquote>` +
                `<h4>${oeTab()}zzz</h4>`,
            stepFunction: keydownTab,
            contentAfterEdit:
                `<p>${oeTab(TAB_WIDTH, false)}xxx</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}${oeTab(TAB_WIDTH, false)}a[b</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}c</p>` +
                `<h1>${oeTab(TAB_WIDTH, false)}${oeTab(TAB_WIDTH, false)}d</h1>` +
                `<h1>${oeTab(TAB_WIDTH, false)}e</h1>` +
                `<blockquote>${oeTab(tabInBlockquote, false)}${oeTab(
                    TAB_WIDTH,
                    false
                )}f]</blockquote>` +
                `<blockquote>g</blockquote>` +
                `<h4>${oeTab(TAB_WIDTH, false)}zzz</h4>`,
            contentAfter:
                `<p>${oeTab(TAB_WIDTH)}xxx</p>` +
                `<p>${oeTab(TAB_WIDTH)}${oeTab(TAB_WIDTH)}a[b</p>` +
                `<p>${oeTab(TAB_WIDTH)}c</p>` +
                `<h1>${oeTab(TAB_WIDTH)}${oeTab(TAB_WIDTH)}d</h1>` +
                `<h1>${oeTab(TAB_WIDTH)}e</h1>` +
                `<blockquote>${oeTab(tabInBlockquote)}${oeTab(TAB_WIDTH)}f]</blockquote>` +
                `<blockquote>g</blockquote>` +
                `<h4>${oeTab(TAB_WIDTH)}zzz</h4>`,
        });
    });

    test("should insert tab characters at the beginning of three separate indented blocks, with line breaks (reversed selection)", async () => {
        const tabInBlockquote = TAB_WIDTH - getIndentWidth("blockquote");

        await testTabulation({
            contentBefore:
                `<p>${oeTab()}xxx</p>` +
                `<p>${oeTab()}a]b<br>c</p>` +
                `<h1>${oeTab()}d<br>e</h1>` +
                `<blockquote>${oeTab()}f[<br>g</blockquote>` +
                `<h4>${oeTab()}zzz</h4>`,
            stepFunction: keydownTab,
            contentAfterEdit:
                `<p>${oeTab(TAB_WIDTH, false)}xxx</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}${oeTab(TAB_WIDTH, false)}a]b</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}c</p>` +
                `<h1>${oeTab(TAB_WIDTH, false)}${oeTab(TAB_WIDTH, false)}d</h1>` +
                `<h1>${oeTab(TAB_WIDTH, false)}e</h1>` +
                `<blockquote>${oeTab(tabInBlockquote, false)}${oeTab(
                    TAB_WIDTH,
                    false
                )}f[</blockquote>` +
                `<blockquote>g</blockquote>` +
                `<h4>${oeTab(TAB_WIDTH, false)}zzz</h4>`,
            contentAfter:
                `<p>${oeTab(TAB_WIDTH)}xxx</p>` +
                `<p>${oeTab(TAB_WIDTH)}${oeTab(TAB_WIDTH)}a]b</p>` +
                `<p>${oeTab(TAB_WIDTH)}c</p>` +
                `<h1>${oeTab(TAB_WIDTH)}${oeTab(TAB_WIDTH)}d</h1>` +
                `<h1>${oeTab(TAB_WIDTH)}e</h1>` +
                `<blockquote>${oeTab(tabInBlockquote)}${oeTab(TAB_WIDTH)}f[</blockquote>` +
                `<blockquote>g</blockquote>` +
                `<h4>${oeTab(TAB_WIDTH)}zzz</h4>`,
        });
    });

    test("should insert tab characters at the beginning of three separate blocks of mixed indentation", async () => {
        const tabInBlockquote = TAB_WIDTH - getIndentWidth("blockquote");

        await testTabulation({
            contentBefore:
                `<p>xxx</p>` +
                `<p>${oeTab()}${oeTab()}a[b</p>` +
                `<h1>${oeTab()}cd</h1>` +
                `<blockquote>e]f</blockquote>` +
                `<h4>zzz</h4>`,
            stepFunction: keydownTab,
            contentAfterEdit:
                `<p>xxx</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}${oeTab(TAB_WIDTH, false)}${oeTab(
                    TAB_WIDTH,
                    false
                )}a[b</p>` +
                `<h1>${oeTab(TAB_WIDTH, false)}${oeTab(TAB_WIDTH, false)}cd</h1>` +
                `<blockquote>${oeTab(tabInBlockquote, false)}e]f</blockquote>` +
                `<h4>zzz</h4>`,
            contentAfter:
                `<p>xxx</p>` +
                `<p>${oeTab(TAB_WIDTH)}${oeTab(TAB_WIDTH)}${oeTab(TAB_WIDTH)}a[b</p>` +
                `<h1>${oeTab(TAB_WIDTH)}${oeTab(TAB_WIDTH)}cd</h1>` +
                `<blockquote>${oeTab(tabInBlockquote)}e]f</blockquote>` +
                `<h4>zzz</h4>`,
        });
    });

    test("should insert tab characters at the beginning of three separate blocks of mixed indentation, with line breaks", async () => {
        const tabInBlockquote = TAB_WIDTH - getIndentWidth("blockquote");

        await testTabulation({
            contentBefore:
                `<p>xxx</p>` +
                `<p>${oeTab()}${oeTab()}a[b<br>c</p>` +
                `<h1>${oeTab()}d<br>e</h1>` +
                `<blockquote>f]<br>g</blockquote>` +
                `<h4>zzz</h4>`,
            stepFunction: keydownTab,
            contentAfterEdit:
                `<p>xxx</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}${oeTab(TAB_WIDTH, false)}${oeTab(
                    TAB_WIDTH,
                    false
                )}a[b</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}c</p>` +
                `<h1>${oeTab(TAB_WIDTH, false)}${oeTab(TAB_WIDTH, false)}d</h1>` +
                `<h1>${oeTab(TAB_WIDTH, false)}e</h1>` +
                `<blockquote>${oeTab(tabInBlockquote, false)}f]</blockquote>` +
                `<blockquote>g</blockquote>` +
                `<h4>zzz</h4>`,
            contentAfter:
                `<p>xxx</p>` +
                `<p>${oeTab(TAB_WIDTH)}${oeTab(TAB_WIDTH)}${oeTab(TAB_WIDTH)}a[b</p>` +
                `<p>${oeTab(TAB_WIDTH)}c</p>` +
                `<h1>${oeTab(TAB_WIDTH)}${oeTab(TAB_WIDTH)}d</h1>` +
                `<h1>${oeTab(TAB_WIDTH)}e</h1>` +
                `<blockquote>${oeTab(tabInBlockquote)}f]</blockquote>` +
                `<blockquote>g</blockquote>` +
                `<h4>zzz</h4>`,
        });
    });

    test("should insert tab characters at the beginning of three separate blocks of mixed indentation, with line breaks (reversed selection)", async () => {
        const tabInBlockquote = TAB_WIDTH - getIndentWidth("blockquote");

        await testTabulation({
            contentBefore:
                `<p>xxx</p>` +
                `<p>${oeTab()}${oeTab()}a]b<br>c</p>` +
                `<h1>${oeTab()}d<br>e</h1>` +
                `<blockquote>f[<br>g</blockquote>` +
                `<h4>zzz</h4>`,
            stepFunction: keydownTab,
            contentAfterEdit:
                `<p>xxx</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}${oeTab(TAB_WIDTH, false)}${oeTab(
                    TAB_WIDTH,
                    false
                )}a]b</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}c</p>` +
                `<h1>${oeTab(TAB_WIDTH, false)}${oeTab(TAB_WIDTH, false)}d</h1>` +
                `<h1>${oeTab(TAB_WIDTH, false)}e</h1>` +
                `<blockquote>${oeTab(tabInBlockquote, false)}f[</blockquote>` +
                `<blockquote>g</blockquote>` +
                `<h4>zzz</h4>`,
            contentAfter:
                `<p>xxx</p>` +
                `<p>${oeTab(TAB_WIDTH)}${oeTab(TAB_WIDTH)}${oeTab(TAB_WIDTH)}a]b</p>` +
                `<p>${oeTab(TAB_WIDTH)}c</p>` +
                `<h1>${oeTab(TAB_WIDTH)}${oeTab(TAB_WIDTH)}d</h1>` +
                `<h1>${oeTab(TAB_WIDTH)}e</h1>` +
                `<blockquote>${oeTab(tabInBlockquote)}f[</blockquote>` +
                `<blockquote>g</blockquote>` +
                `<h4>zzz</h4>`,
        });
    });

    test("should insert tab characters at the beginning of three separate blocks with tabs in them", async () => {
        const tabAfterA = TAB_WIDTH - getCharWidth("p", "a");
        const tabAfterB = TAB_WIDTH - getCharWidth("p", "b");
        const tabAfterCinH1 = TAB_WIDTH - getCharWidth("h1", "c");
        const tabAfterDinH1 = TAB_WIDTH - getCharWidth("h1", "d");
        const tabInBlockquote = TAB_WIDTH - getIndentWidth("blockquote");
        const tabAfterEinBlockquote = TAB_WIDTH - getCharWidth("blockquote", "e"); // in bloquote, after a tab

        await testTabulation({
            contentBefore:
                `<p>xxx</p>` +
                `<p>${oeTab()}a[${oeTab()}b${oeTab()}</p>` +
                `<h1>c${oeTab()}d${oeTab()}</h1>` +
                `<blockquote>e${oeTab()}]f</blockquote>` +
                `<h4>zzz</h4>`,
            stepFunction: keydownTab,
            contentAfterEdit:
                `<p>xxx</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}${oeTab(TAB_WIDTH, false)}a[${oeTab(
                    tabAfterA,
                    false
                )}b${oeTab(tabAfterB, false)}</p>` +
                `<h1>${oeTab(TAB_WIDTH, false)}c${oeTab(tabAfterCinH1, false)}d${oeTab(
                    tabAfterDinH1,
                    false
                )}</h1>` +
                `<blockquote>${oeTab(tabInBlockquote, false)}e${oeTab(
                    tabAfterEinBlockquote,
                    false
                )}]f</blockquote>` +
                `<h4>zzz</h4>`,
            contentAfter:
                `<p>xxx</p>` +
                `<p>${oeTab(TAB_WIDTH)}${oeTab(TAB_WIDTH)}a[${oeTab(tabAfterA)}b${oeTab(
                    tabAfterB
                )}</p>` +
                `<h1>${oeTab(TAB_WIDTH)}c${oeTab(tabAfterCinH1)}d${oeTab(tabAfterDinH1)}</h1>` +
                `<blockquote>${oeTab(tabInBlockquote)}e${oeTab(
                    tabAfterEinBlockquote
                )}]f</blockquote>` +
                `<h4>zzz</h4>`,
        });
    });

    test("should insert tab characters at the beginning of three separate blocks with tabs in them, with line breaks", async () => {
        const tabAfterA = TAB_WIDTH - getCharWidth("p", "a");
        const tabAfterCinH1 = TAB_WIDTH - getCharWidth("h1", "c");
        const tabAfterDinH1 = TAB_WIDTH - getCharWidth("h1", "d");
        const tabInBlockquote = TAB_WIDTH - getIndentWidth("blockquote");
        const tabAfterEinBlockquote = TAB_WIDTH - getCharWidth("blockquote", "e"); // in bloquote, after a tab

        await testTabulation({
            contentBefore:
                `<p>xxx</p>` +
                `<p>${oeTab()}a[${oeTab()}b<br>${oeTab()}</p>` +
                `<h1>c${oeTab()}<br>d${oeTab()}</h1>` +
                `<blockquote>e${oeTab()}]f</blockquote>` +
                `<h4>zzz</h4>`,
            stepFunction: keydownTab,
            contentAfterEdit:
                `<p>xxx</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}${oeTab(TAB_WIDTH, false)}a[${oeTab(
                    tabAfterA,
                    false
                )}b</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}${oeTab(TAB_WIDTH, false)}</p>` +
                `<h1>${oeTab(TAB_WIDTH, false)}c${oeTab(tabAfterCinH1, false)}</h1>` +
                `<h1>${oeTab(TAB_WIDTH, false)}d${oeTab(tabAfterDinH1, false)}</h1>` +
                `<blockquote>${oeTab(tabInBlockquote, false)}e${oeTab(
                    tabAfterEinBlockquote,
                    false
                )}]f</blockquote>` +
                `<h4>zzz</h4>`,
            contentAfter:
                `<p>xxx</p>` +
                `<p>${oeTab(TAB_WIDTH)}${oeTab(TAB_WIDTH)}a[${oeTab(tabAfterA)}b</p>` +
                `<p>${oeTab(TAB_WIDTH)}${oeTab(TAB_WIDTH)}</p>` +
                `<h1>${oeTab(TAB_WIDTH)}c${oeTab(tabAfterCinH1)}</h1>` +
                `<h1>${oeTab(TAB_WIDTH)}d${oeTab(tabAfterDinH1)}</h1>` +
                `<blockquote>${oeTab(tabInBlockquote)}e${oeTab(
                    tabAfterEinBlockquote
                )}]f</blockquote>` +
                `<h4>zzz</h4>`,
        });
    });

    test("should insert tab characters at the beginning of three separate blocks with tabs in them, with line breaks (reversed selection)", async () => {
        const tabAfterA = TAB_WIDTH - getCharWidth("p", "a");
        const tabAfterCinH1 = TAB_WIDTH - getCharWidth("h1", "c");
        const tabAfterDinH1 = TAB_WIDTH - getCharWidth("h1", "d");
        const tabInBlockquote = TAB_WIDTH - getIndentWidth("blockquote");
        const tabAfterEinBlockquote = TAB_WIDTH - getCharWidth("blockquote", "e"); // in bloquote, after a tab

        await testTabulation({
            contentBefore:
                `<p>xxx</p>` +
                `<p>${oeTab()}a]${oeTab()}b<br>${oeTab()}</p>` +
                `<h1>c${oeTab()}<br>d${oeTab()}</h1>` +
                `<blockquote>e${oeTab()}[f</blockquote>` +
                `<h4>zzz</h4>`,
            stepFunction: keydownTab,
            contentAfterEdit:
                `<p>xxx</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}${oeTab(TAB_WIDTH, false)}a]${oeTab(
                    tabAfterA,
                    false
                )}b</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}${oeTab(TAB_WIDTH, false)}</p>` +
                `<h1>${oeTab(TAB_WIDTH, false)}c${oeTab(tabAfterCinH1, false)}</h1>` +
                `<h1>${oeTab(TAB_WIDTH, false)}d${oeTab(tabAfterDinH1, false)}</h1>` +
                `<blockquote>${oeTab(tabInBlockquote, false)}e${oeTab(
                    tabAfterEinBlockquote,
                    false
                )}[f</blockquote>` +
                `<h4>zzz</h4>`,
            contentAfter:
                `<p>xxx</p>` +
                `<p>${oeTab(TAB_WIDTH)}${oeTab(TAB_WIDTH)}a]${oeTab(tabAfterA)}b</p>` +
                `<p>${oeTab(TAB_WIDTH)}${oeTab(TAB_WIDTH)}</p>` +
                `<h1>${oeTab(TAB_WIDTH)}c${oeTab(tabAfterCinH1)}</h1>` +
                `<h1>${oeTab(TAB_WIDTH)}d${oeTab(tabAfterDinH1)}</h1>` +
                `<blockquote>${oeTab(tabInBlockquote)}e${oeTab(
                    tabAfterEinBlockquote
                )}[f</blockquote>` +
                `<h4>zzz</h4>`,
        });
    });

    test("should insert tab characters in blocks and indent lists", async () => {
        const tabAfterA = TAB_WIDTH - getCharWidth("p", "a");
        const tabAfterB = TAB_WIDTH - getCharWidth("p", "b");
        const tabAfterCinNestedLI =
            TAB_WIDTH - ((2 * getIndentWidth("li") + getCharWidth("li", "c")) % TAB_WIDTH);
        const tabAfterD = TAB_WIDTH - getCharWidth("li", "d"); // in LI, after a tab
        const tabInDoubleNestedList = TAB_WIDTH - ((3 * getIndentWidth("li")) % TAB_WIDTH);
        const tabAfterE = TAB_WIDTH - getCharWidth("li", "e"); // in LI, after a tab
        const tabInBlockquote = TAB_WIDTH - getIndentWidth("blockquote");
        const tabAfterFinBlockquote = TAB_WIDTH - getCharWidth("blockquote", "f"); // in blockquote, after a tab

        // prettier-ignore
        await testTabulation({
            // Obs: cannot use `unformat` for tests with tabs (as it removes the \t chars)
            contentBefore:
                `<p>${oeTab()}a[${oeTab()}b${oeTab()}</p>` +
                `<ul>` +
                    `<li><p>c${oeTab()}d${oeTab()}</p>` +
                        `<ul>` +
                            `<li>${oeTab()}e${oeTab()}</li>` +
                        `</ul>` +
                    `</li>` +
                `</ul>` +
                `<blockquote>f${oeTab()}]g</blockquote>`,
            stepFunction: keydownTab,
            contentAfterEdit:
                `<p>${oeTab(TAB_WIDTH, false)}${oeTab(TAB_WIDTH, false)}a[${oeTab(tabAfterA, false)}b${oeTab(tabAfterB,false)}</p>` +
                `<ul>` +
                    `<li class="oe-nested">` +
                        `<ul>` +
                            `<li><p>c${oeTab(tabAfterCinNestedLI, false)}d${oeTab(tabAfterD, false)}</p>` +
                                `<ul>` +
                                    `<li>${oeTab(tabInDoubleNestedList, false)}e${oeTab(tabAfterE, false)}</li>` +
                                `</ul>` +
                            `</li>` +
                        `</ul>` +
                    `</li>` +
                `</ul>` +
                `<blockquote>${oeTab(tabInBlockquote, false)}f${oeTab(tabAfterFinBlockquote, false)}]g</blockquote>`,
            contentAfter:
                `<p>${oeTab(TAB_WIDTH)}${oeTab(TAB_WIDTH)}a[${oeTab(tabAfterA)}b${oeTab(tabAfterB)}</p>` +
                `<ul>` +
                    `<li class="oe-nested">` +
                        `<ul>` +
                            `<li><p>c${oeTab(tabAfterCinNestedLI)}d${oeTab(tabAfterD)}</p>` +
                                `<ul>` +
                                    `<li>${oeTab(tabInDoubleNestedList)}e${oeTab(tabAfterE)}</li>` +
                                `</ul>` +
                            `</li>` +
                        `</ul>` +
                    `</li>` +
                `</ul>` +
                `<blockquote>${oeTab(tabInBlockquote)}f${oeTab(tabAfterFinBlockquote)}]g</blockquote>`,
        });
    });

    test("should insert tab characters in blocks and indent lists, with line breaks", async () => {
        const tabAfterCinNestedLI =
            TAB_WIDTH - ((2 * getIndentWidth("li") + getCharWidth("li", "c")) % TAB_WIDTH);
        const tabAfterDinNestedLI = TAB_WIDTH - (getCharWidth("li", "d") % TAB_WIDTH); // in LI, after a tab
        const tabInDoubleNestedList = TAB_WIDTH - ((3 * getIndentWidth("li")) % TAB_WIDTH);
        const tabAfterE = TAB_WIDTH - getCharWidth("li", "e"); // in LI, after a tab
        const tabInBlockquote = TAB_WIDTH - getIndentWidth("blockquote");
        const tabAfterFinBlockquote = TAB_WIDTH - getCharWidth("blockquote", "f"); // in blockquote, after a tab

        // prettier-ignore
        await testTabulation({
            // Obs: cannot use `unformat` for tests with tabs (as it removes the \t chars)
            contentBefore:
                `<p>${oeTab()}a<br>[${oeTab()}b<br>${oeTab()}</p>` +
                `<ul>` +
                    `<li><p>c${oeTab()}d${oeTab()}</p>` +
                        `<ul>` +
                            `<li>${oeTab()}e${oeTab()}</li>` +
                        `</ul>` +
                    `</li>` +
                `</ul>` +
                `<blockquote>f${oeTab()}<br>]g</blockquote>`,
            stepFunction: keydownTab,
            contentAfterEdit:
                `<p>${oeTab(TAB_WIDTH, false)}a</p>` +
                `<p>[${oeTab(TAB_WIDTH, false)}${oeTab(TAB_WIDTH, false)}b</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}${oeTab(TAB_WIDTH, false)}</p>` +
                `<ul>` +
                    `<li class="oe-nested">` +
                        `<ul>` +
                            `<li><p>c${oeTab(tabAfterCinNestedLI, false)}d${oeTab(tabAfterDinNestedLI, false)}</p>` +
                                `<ul>` +
                                    `<li>${oeTab(tabInDoubleNestedList, false)}e${oeTab(tabAfterE, false)}</li>` +
                                `</ul>` +
                            `</li>` +
                        `</ul>` +
                    `</li>` +
                `</ul>` +
                `<blockquote>${oeTab(tabInBlockquote, false)}f${oeTab(tabAfterFinBlockquote, false)}</blockquote>` +
                `<blockquote>${oeTab(tabInBlockquote, false)}]g</blockquote>`,
            contentAfter:
                `<p>${oeTab(TAB_WIDTH)}a</p>` +
                `<p>[${oeTab(TAB_WIDTH)}${oeTab(TAB_WIDTH)}b</p>` +
                `<p>${oeTab(TAB_WIDTH)}${oeTab(TAB_WIDTH)}</p>` +
                `<ul>` +
                    `<li class="oe-nested">` +
                        `<ul>` +
                            `<li><p>c${oeTab(tabAfterCinNestedLI)}d${oeTab(tabAfterDinNestedLI)}</p>` +
                                `<ul>` +
                                    `<li>${oeTab(tabInDoubleNestedList)}e${oeTab(tabAfterE)}</li>` +
                                `</ul>` +
                            `</li>` +
                        `</ul>` +
                    `</li>` +
                `</ul>` +
                `<blockquote>${oeTab(tabInBlockquote)}f${oeTab(tabAfterFinBlockquote)}</blockquote>` +
                `<blockquote>${oeTab(tabInBlockquote)}]g</blockquote>`,
        });
    });

    test("should insert tab characters in blocks and indent lists, with line breaks (reversed selection)", async () => {
        const tabAfterCinNestedLI =
            TAB_WIDTH - ((2 * getIndentWidth("li") + getCharWidth("li", "c")) % TAB_WIDTH);
        const tabAfterDinNestedLI = TAB_WIDTH - (getCharWidth("li", "d") % TAB_WIDTH); // in LI, after a tab
        const tabInDoubleNestedList = TAB_WIDTH - ((3 * getIndentWidth("li")) % TAB_WIDTH);
        const tabAfterE = TAB_WIDTH - getCharWidth("li", "e"); // in LI, after a tab
        const tabInBlockquote = TAB_WIDTH - getIndentWidth("blockquote");
        const tabAfterFinBlockquote = TAB_WIDTH - getCharWidth("blockquote", "f"); // in blockquote, after a tab

        // prettier-ignore
        await testTabulation({
            // Obs: cannot use `unformat` for tests with tabs (as it removes the \t chars)
            contentBefore:
                `<p>${oeTab()}a<br>]${oeTab()}b<br>${oeTab()}</p>` +
                `<ul>` +
                    `<li><p>c${oeTab()}d${oeTab()}</p>` +
                        `<ul>` +
                            `<li>${oeTab()}e${oeTab()}</li>` +
                        `</ul>` +
                    `</li>` +
                `</ul>` +
                `<blockquote>f${oeTab()}<br>[g</blockquote>`,
            stepFunction: keydownTab,
            contentAfterEdit:
                `<p>${oeTab(TAB_WIDTH, false)}a</p>` +
                `<p>]${oeTab(TAB_WIDTH, false)}${oeTab(TAB_WIDTH, false)}b</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}${oeTab(TAB_WIDTH, false)}</p>` +
                `<ul>` +
                    `<li class="oe-nested">` +
                        `<ul>` +
                            `<li><p>c${oeTab(tabAfterCinNestedLI, false)}d${oeTab(tabAfterDinNestedLI, false)}</p>` +
                                `<ul>` +
                                    `<li>${oeTab(tabInDoubleNestedList, false)}e${oeTab(tabAfterE, false)}</li>` +
                                `</ul>` +
                            `</li>` +
                        `</ul>` +
                    `</li>` +
                `</ul>` +
                `<blockquote>${oeTab(tabInBlockquote, false)}f${oeTab(tabAfterFinBlockquote, false)}</blockquote>` +
                `<blockquote>${oeTab(tabInBlockquote, false)}[g</blockquote>`,
            contentAfter:
                `<p>${oeTab(TAB_WIDTH)}a</p>` +
                `<p>]${oeTab(TAB_WIDTH)}${oeTab(TAB_WIDTH)}b</p>` +
                `<p>${oeTab(TAB_WIDTH)}${oeTab(TAB_WIDTH)}</p>` +
                `<ul>` +
                    `<li class="oe-nested">` +
                        `<ul>` +
                            `<li><p>c${oeTab(tabAfterCinNestedLI)}d${oeTab(tabAfterDinNestedLI)}</p>` +
                                `<ul>` +
                                    `<li>${oeTab(tabInDoubleNestedList)}e${oeTab(tabAfterE)}</li>` +
                                `</ul>` +
                            `</li>` +
                        `</ul>` +
                    `</li>` +
                `</ul>` +
                `<blockquote>${oeTab(tabInBlockquote)}f${oeTab(tabAfterFinBlockquote)}</blockquote>` +
                `<blockquote>${oeTab(tabInBlockquote)}[g</blockquote>`,
        });
    });

    test("should indent only contenteditable paragraph-related blocks", async () => {
        const tabInBlockquote = TAB_WIDTH - getIndentWidth("blockquote");

        await testTabulation({
            contentBefore:
                `<p>[xxx</p>` +
                `<div class="o-paragraph">ab</div>` +
                `<div contenteditable="false">cd</div>` +
                `<h1>ef</h1>` +
                `<blockquote>gh]</blockquote>`,
            stepFunction: keydownTab,
            contentAfterEdit:
                `<p>${oeTab(TAB_WIDTH, false)}[xxx</p>` +
                `<div class="o-paragraph">${oeTab(TAB_WIDTH, false)}ab</div>` +
                `<div contenteditable="false">cd</div>` +
                `<h1>${oeTab(TAB_WIDTH, false)}ef</h1>` +
                `<blockquote>${oeTab(tabInBlockquote, false)}gh]</blockquote>`,
            contentAfter:
                `<p>${oeTab(TAB_WIDTH)}[xxx</p>` +
                `<div>${oeTab(TAB_WIDTH)}ab</div>` +
                `<div contenteditable="false">cd</div>` +
                `<h1>${oeTab(TAB_WIDTH)}ef</h1>` +
                `<blockquote>${oeTab(tabInBlockquote)}gh]</blockquote>`,
        });
    });

    test.tags("desktop");
    test("inserting a tab should not impact <br>", async () => {
        await testTabulation({
            contentBefore: `<p>a<br>[]b</p>`,
            stepFunction: keydownTab,
            contentAfterEdit: `<p>a<br>${oeTab(TAB_WIDTH, false)}[]b</p>`,
            contentAfter: `<p>a<br>${oeTab(TAB_WIDTH)}[]b</p>`,
        });
    });

    test("should not insert a tab character in a non-editable element", async () => {
        await testTabulation({
            contentBefore: `<div contenteditable="false"><div>[]<textarea></textarea></div></div>`,
            stepFunction: keydownTab,
            contentAfter: `<div contenteditable="false"><div>[]<textarea></textarea></div></div>`,
        });
    });
});

describe("delete backward tabulation", () => {
    const tabAfterA = TAB_WIDTH - getCharWidth("p", "a");
    test("should remove one tab character (1)", async () => {
        await testEditor({
            contentBefore: `<p>a${oeTab(tabAfterA)}[]b</p>`,
            stepFunction: async (editor) => {
                deleteBackward(editor);
            },
            contentAfter: `<p>a[]b</p>`,
        });
    });

    test("should remove one tab character (2)", async () => {
        await testEditor({
            contentBefore: `<p>a${oeTab(tabAfterA)}[]${oeTab()}b</p>`,
            stepFunction: async (editor) => {
                deleteBackward(editor);
            },
            contentAfter: `<p>a[]${oeTab(tabAfterA)}b</p>`,
        });
    });

    test("should remove two tab characters (1)", async () => {
        await testEditor({
            contentBefore: `<p>a${oeTab(tabAfterA)}${oeTab()}[]b</p>`,
            stepFunction: async (editor) => {
                deleteBackward(editor);
                deleteBackward(editor);
            },
            contentAfter: `<p>a[]b</p>`,
        });
    });

    test("should remove two tab characters (2)", async () => {
        await testEditor({
            contentBefore: `<p>a${oeTab(tabAfterA)}${oeTab()}[]${oeTab()}b</p>`,
            stepFunction: async (editor) => {
                deleteBackward(editor);
                deleteBackward(editor);
            },
            contentAfter: `<p>a[]${oeTab(tabAfterA)}b</p>`,
        });
    });

    test("should remove three tab characters", async () => {
        await testEditor({
            contentBefore: `<p>a${oeTab()}${oeTab()}${oeTab()}[]b</p>`,
            stepFunction: async (editor) => {
                deleteBackward(editor);
                deleteBackward(editor);
                deleteBackward(editor);
            },
            contentAfter: `<p>a[]b</p>`,
        });
    });
});

describe("delete forward tabulation", () => {
    const tabAfterA = TAB_WIDTH - getCharWidth("p", "a");
    test("should remove one tab character (1)", async () => {
        await testTabulation({
            contentBefore: `<p>a[]${oeTab(tabAfterA)}b1</p>`,
            stepFunction: async (editor) => {
                deleteForward(editor);
            },
            contentAfter: `<p>a[]b1</p>`,
        });
    });

    test("should remove one tab character (2)", async () => {
        await testTabulation({
            contentBefore: `<p>a${oeTab(tabAfterA)}[]${oeTab()}b2</p>`,
            stepFunction: async (editor) => {
                deleteForward(editor);
            },
            contentAfter: `<p>a${oeTab(tabAfterA)}[]b2</p>`,
        });
    });

    test("should remove one tab character (3)", async () => {
        await testTabulation({
            contentBefore: `<p>a[]${oeTab(tabAfterA)}${oeTab()}b3</p>`,
            stepFunction: async (editor) => {
                deleteForward(editor);
            },
            contentAfter: `<p>a[]${oeTab(tabAfterA)}b3</p>`,
        });
    });

    test("should remove two tab characters (1)", async () => {
        await testEditor({
            contentBefore: `<p>a[]${oeTab(tabAfterA)}${oeTab()}b1</p>`,
            stepFunction: async (editor) => {
                deleteForward(editor);
                deleteForward(editor);
            },
            contentAfter: `<p>a[]b1</p>`,
        });
    });

    test("should remove two tab characters (2)", async () => {
        await testEditor({
            contentBefore: `<p>a[]${oeTab(tabAfterA)}${oeTab()}${oeTab()}b2</p>`,
            stepFunction: async (editor) => {
                deleteForward(editor);
                deleteForward(editor);
            },
            contentAfter: `<p>a[]${oeTab(tabAfterA)}b2</p>`,
        });
    });

    test("should remove two tab characters (3)", async () => {
        await testEditor({
            contentBefore: `<p>a${oeTab(tabAfterA)}[]${oeTab()}${oeTab()}b3</p>`,
            stepFunction: async (editor) => {
                deleteForward(editor);
                deleteForward(editor);
            },
            contentAfter: `<p>a${oeTab(tabAfterA)}[]b3</p>`,
        });
    });

    test("should remove three tab characters", async () => {
        await testEditor({
            contentBefore: `<p>a[]${oeTab()}${oeTab()}${oeTab()}b</p>`,
            stepFunction: async (editor) => {
                deleteForward(editor);
                deleteForward(editor);
                deleteForward(editor);
            },
            contentAfter: `<p>a[]b</p>`,
        });
    });
});

describe("delete mixed tabulation", () => {
    const tabAfterA = TAB_WIDTH - getCharWidth("p", "a");
    test("should remove all tab characters (1)", async () => {
        await testEditor({
            contentBefore: `<p>a${oeTab(tabAfterA)}[]${oeTab()}b1</p>`,
            stepFunction: async (editor) => {
                deleteForward(editor);
                deleteBackward(editor);
            },
            contentAfter: `<p>a[]b1</p>`,
        });
    });

    test("should remove all tab characters (2)", async () => {
        await testEditor({
            contentBefore: `<p>a${oeTab(tabAfterA)}[]${oeTab()}b2</p>`,
            stepFunction: async (editor) => {
                deleteBackward(editor);
                deleteForward(editor);
            },
            contentAfter: `<p>a[]b2</p>`,
        });
    });

    test("should remove all tab characters (3)", async () => {
        await testEditor({
            contentBefore: `<p>a${oeTab(tabAfterA)}${oeTab()}[]${oeTab()}b3</p>`,
            stepFunction: async (editor) => {
                deleteBackward(editor);
                deleteForward(editor);
                deleteBackward(editor);
            },
            contentAfter: `<p>a[]b3</p>`,
        });
    });

    test("should remove all tab characters (4)", async () => {
        await testEditor({
            contentBefore: `<p>a${oeTab(tabAfterA)}[]${oeTab()}${oeTab()}b4</p>`,
            stepFunction: async (editor) => {
                deleteForward(editor);
                deleteBackward(editor);
                deleteForward(editor);
            },
            contentAfter: `<p>a[]b4</p>`,
        });
    });
});

describe("remove tabulation with shift+tab", () => {
    test("should not remove a non-leading tab character", async () => {
        function oeTab(size, contenteditable = true) {
            return (
                `<span class="oe-tabs"` +
                (size ? ` style="width: ${size.toFixed(1)}px;"` : "") +
                (contenteditable ? "" : ' contenteditable="false"') +
                `>\u0009</span>\u200B`
            );
        }
        const tabAfterA = TAB_WIDTH - getCharWidth("p", "a");
        await testEditor({
            contentBefore: `<p>a${oeTab(tabAfterA)}[]b</p>`,
            stepFunction: keydownShiftTab,
            contentAfterEdit: `<p>a${oeTab(tabAfterA, false)}[]b</p>`,
            contentAfter: `<p>a${oeTab(tabAfterA)}[]b</p>`,
        });
    });

    test("should remove a tab character", async () => {
        await testEditor({
            contentBefore: `<p>${oeTab()}a[]b</p>`,
            stepFunction: keydownShiftTab,
            contentAfter: `<p>a[]b</p>`,
        });
    });

    test("should keep selection and remove a tab character from the beginning of the paragraph", async () => {
        await testEditor({
            contentBefore: `<p>${oeTab()}a[xxx]b</p>`,
            stepFunction: keydownShiftTab,
            contentAfter: `<p>a[xxx]b</p>`,
        });
    });

    test("should remove two tab characters", async () => {
        await testEditor({
            contentBefore: `<p>${oeTab()}${oeTab()}a[]b</p>`,
            stepFunction: async (editor) => {
                await keydownShiftTab(editor);
                await keydownShiftTab(editor);
            },
            contentAfter: `<p>a[]b</p>`,
        });
    });

    test("should remove tab characters from the beginning of two separate paragraphs", async () => {
        await testEditor({
            contentBefore: `<p>${oeTab()}a[b</p>` + `<p>${oeTab()}c]d</p>`,
            stepFunction: keydownShiftTab,
            contentAfter: `<p>a[b</p>` + `<p>c]d</p>`,
        });
    });

    test("should remove tab characters from the beginning of two separate double-indented paragraphs", async () => {
        await testTabulation({
            contentBefore: `<p>${oeTab()}${oeTab()}a[b</p>` + `<p>${oeTab()}${oeTab()}c]d</p>`,
            stepFunction: keydownShiftTab,
            contentAfterEdit:
                `<p>${oeTab(TAB_WIDTH, false)}a[b</p>` + `<p>${oeTab(TAB_WIDTH, false)}c]d</p>`,
            contentAfter: `<p>${oeTab(TAB_WIDTH)}a[b</p>` + `<p>${oeTab(TAB_WIDTH)}c]d</p>`,
        });
    });

    test("should remove tab characters from the beginning of two separate paragraphs of mixed indentations (1)", async () => {
        await testTabulation({
            contentBefore: `<p>${oeTab()}${oeTab()}a[b</p>` + `<p>${oeTab()}c]d</p>`,
            stepFunction: keydownShiftTab,
            contentAfterEdit: `<p>${oeTab(TAB_WIDTH, false)}a[b</p>` + `<p>c]d</p>`,
            contentAfter: `<p>${oeTab(TAB_WIDTH)}a[b</p>` + `<p>c]d</p>`,
        });
    });

    test("should remove tab characters from the beginning of two separate paragraphs of mixed indentations (2)", async () => {
        await testTabulation({
            contentBefore: `<p>a[b</p>` + `<p>${oeTab()}c]d</p>`,
            stepFunction: keydownShiftTab,
            contentAfter: `<p>a[b</p>` + `<p>c]d</p>`,
        });
    });

    test("should remove tab characters from the beginning of two separate paragraphs with tabs in them", async () => {
        const tabAfterA = TAB_WIDTH - getCharWidth("p", "a");
        const tabAfterB = TAB_WIDTH - getCharWidth("p", "b");
        const tabAfterC = TAB_WIDTH - getCharWidth("p", "c");
        const tabAfterD = TAB_WIDTH - getCharWidth("p", "d");
        await testTabulation({
            contentBefore:
                `<p>${oeTab(TAB_WIDTH)}a[${oeTab(tabAfterA)}b${oeTab(tabAfterB)}</p>` +
                `<p>c${oeTab(tabAfterC)}]d${oeTab(tabAfterD)}</p>`,
            stepFunction: keydownShiftTab,
            contentAfter:
                `<p>a[${oeTab(tabAfterA)}b${oeTab(tabAfterB)}</p>` +
                `<p>c${oeTab(tabAfterC)}]d${oeTab(tabAfterD)}</p>`,
        });
    });

    test("should remove tab characters from the beginning of three separate blocks", async () => {
        await testEditor({
            contentBefore:
                `<p>xxx</p>` +
                `<p>${oeTab()}a[b</p>` +
                `<h1>${oeTab()}cd</h1>` +
                `<blockquote>${oeTab()}e]f</blockquote>` +
                `<h4>zzz</h4>`,
            stepFunction: keydownShiftTab,
            contentAfter:
                `<p>xxx</p>` +
                `<p>a[b</p>` +
                `<h1>cd</h1>` +
                `<blockquote>e]f</blockquote>` +
                `<h4>zzz</h4>`,
        });
    });

    test("should remove tab characters from the beginning of three separate blocks of mixed indentation", async () => {
        await testTabulation({
            contentBefore:
                `<p>xxx</p>` +
                `<p>${oeTab()}${oeTab()}a[b</p>` +
                `<h1>${oeTab()}cd</h1>` +
                `<blockquote>e]f</blockquote>` +
                `<h4>zzz</h4>`,
            stepFunction: keydownShiftTab,
            contentAfterEdit:
                `<p>xxx</p>` +
                `<p>${oeTab(TAB_WIDTH, false)}a[b</p>` +
                `<h1>cd</h1>` +
                `<blockquote>e]f</blockquote>` +
                `<h4>zzz</h4>`,
            contentAfter:
                `<p>xxx</p>` +
                `<p>${oeTab(TAB_WIDTH)}a[b</p>` +
                `<h1>cd</h1>` +
                `<blockquote>e]f</blockquote>` +
                `<h4>zzz</h4>`,
        });
    });

    test("should remove tab characters from the beginning of three separate blocks with tabs in them", async () => {
        const tabAfterA = TAB_WIDTH - getCharWidth("p", "a");
        const tabAfterB = TAB_WIDTH - getCharWidth("p", "b");
        const tabAfterCinH1 = TAB_WIDTH - getCharWidth("h1", "c");
        const tabAfterDinH1 = TAB_WIDTH - getCharWidth("h1", "d");
        const tabAfterEinBlockquote =
            TAB_WIDTH - (getIndentWidth("blockquote") + getCharWidth("blockquote", "e"));

        await testTabulation({
            contentBefore:
                `<p>xxx</p>` +
                `<p>${oeTab()}a[${oeTab()}b${oeTab()}</p>` +
                `<h1>${oeTab()}c${oeTab()}d${oeTab()}</h1>` +
                `<blockquote>${oeTab()}e${oeTab()}]f</blockquote>` +
                `<h4>zzz</h4>`,
            stepFunction: keydownShiftTab,
            contentAfterEdit:
                `<p>xxx</p>` +
                `<p>a[${oeTab(tabAfterA, false)}b${oeTab(tabAfterB, false)}</p>` +
                `<h1>c${oeTab(tabAfterCinH1, false)}d${oeTab(tabAfterDinH1, false)}</h1>` +
                `<blockquote>e${oeTab(tabAfterEinBlockquote, false)}]f</blockquote>` +
                `<h4>zzz</h4>`,
            contentAfter:
                `<p>xxx</p>` +
                `<p>a[${oeTab(tabAfterA)}b${oeTab(tabAfterB)}</p>` +
                `<h1>c${oeTab(tabAfterCinH1)}d${oeTab(tabAfterDinH1)}</h1>` +
                `<blockquote>e${oeTab(tabAfterEinBlockquote)}]f</blockquote>` +
                `<h4>zzz</h4>`,
        });
    });

    test("should remove tab characters from the beginning of blocks and outdent lists", async () => {
        const tabAfterA = TAB_WIDTH - getCharWidth("p", "a");
        const tabAfterB = TAB_WIDTH - getCharWidth("p", "b");
        const tabAfterCinLI =
            TAB_WIDTH - ((getIndentWidth("li") + getCharWidth("li", "c")) % TAB_WIDTH);
        const tabAfterD = TAB_WIDTH - getCharWidth("li", "d"); // in LI, after a tab
        const tabAfterE = TAB_WIDTH - getCharWidth("li", "e"); // in LI, after a tab
        const tabInNestedList = TAB_WIDTH - ((2 * getIndentWidth("li")) % TAB_WIDTH);
        const tabAfterFinBlockquote =
            TAB_WIDTH - (getIndentWidth("blockquote") + getCharWidth("blockquote", "f"));

        await testTabulation({
            contentBefore:
                `<p>${oeTab()}${oeTab()}a[${oeTab()}b${oeTab()}</p>` +
                `<ul>` +
                `<li class="oe-nested"><ul><li><p>c${oeTab()}d${oeTab()}</p>` +
                `<ul><li>${oeTab()}e${oeTab()}</li></ul></li></ul></li>` +
                `</ul>` +
                `<blockquote>${oeTab()}f${oeTab()}]g</blockquote>`,
            stepFunction: keydownShiftTab,
            contentAfterEdit:
                `<p>${oeTab(TAB_WIDTH, false)}a[${oeTab(tabAfterA, false)}b${oeTab(
                    tabAfterB,
                    false
                )}</p>` +
                `<ul>` +
                `<li><p>c${oeTab(tabAfterCinLI, false)}d${oeTab(tabAfterD, false)}</p>` +
                `<ul><li>${oeTab(tabInNestedList, false)}e${oeTab(
                    tabAfterE,
                    false
                )}</li></ul></li>` +
                `</ul>` +
                `<blockquote>f${oeTab(tabAfterFinBlockquote, false)}]g</blockquote>`,
            contentAfter:
                `<p>${oeTab(TAB_WIDTH)}a[${oeTab(tabAfterA)}b${oeTab(tabAfterB)}</p>` +
                `<ul>` +
                `<li><p>c${oeTab(tabAfterCinLI)}d${oeTab(tabAfterD)}</p>` +
                `<ul><li>${oeTab(tabInNestedList)}e${oeTab(tabAfterE)}</li></ul></li>` +
                `</ul>` +
                `<blockquote>f${oeTab(tabAfterFinBlockquote)}]g</blockquote>`,
        });
    });

    test("should remove a tab character from formatted text", async () => {
        await testEditor({
            contentBefore: `<p><strong>${oeTab()}a[]b</strong></p>`,
            stepFunction: keydownShiftTab,
            contentAfter: `<p><strong>a[]b</strong></p>`,
        });
    });

    test("should remove tab characters from the beginning of two separate formatted paragraphs", async () => {
        await testEditor({
            contentBefore:
                `<p>${oeTab()}<strong>a[b</strong></p>` + `<p>${oeTab()}<strong>c]d</strong></p>`,
            stepFunction: keydownShiftTab,
            contentAfter: `<p><strong>a[b</strong></p>` + `<p><strong>c]d</strong></p>`,
        });
    });

    test("should remove a tab character from styled text", async () => {
        await testEditor({
            contentBefore: `<p><font style="background-color: rgb(255,255,0);">${oeTab()}a[]b</font></p>`,
            stepFunction: keydownShiftTab,
            contentAfter: `<p><font style="background-color: rgb(255,255,0);">a[]b</font></p>`,
        });
    });
});

function checkTabsAlignment(el, isRtl = true) {
    const referenceRect = el.firstElementChild?.getBoundingClientRect();
    for (const tab of el.querySelectorAll("span.oe-tabs")) {
        const r = tab.getBoundingClientRect();
        const rel = Math.abs(isRtl ? r.left - referenceRect.right : r.right - referenceRect.left);
        const mismatch = (rel + 0.5) % 40; // GRID_COLUMN_WIDTH
        expect(Math.abs(mismatch)).toBeCloseTo(0.5);
    }
}

describe("update tab width", () => {
    test("should update tab width on content change", async () => {
        const tabAfterA = TAB_WIDTH - getCharWidth("p", "a");
        const tabAfterAA = TAB_WIDTH - 2 * getCharWidth("p", "a");
        await testEditor({
            contentBefore: `<p><span>a[]</span>${oeTab(tabAfterA)}</p>`,
            stepFunction: async (editor) => {
                await insertText(editor, "a");
            },
            contentAfter: `<p><span>aa[]</span>${oeTab(tabAfterAA)}</p>`,
        });
    });

    test("should update tab width on content change (RTL)", async () => {
        const tabAfterA = TAB_WIDTH - getCharWidth("p", "a");
        const tabAfterAA = TAB_WIDTH - 2 * getCharWidth("p", "a");
        await testEditor({
            direction: "rtl",
            contentBefore: `<p><span>a[]</span>${oeTab(tabAfterA)}</p>`,
            stepFunction: async (editor) => {
                await insertText(editor, "a");
            },
            contentAfter: `<p><span>aa[]</span>${oeTab(tabAfterAA)}</p>`,
        });
    });

    test("should update multiple tab widths on multiple lines (RTL)", async () => {
        const test = "امتحان";
        // Nine times the test string separated by tabs, with the cursor at the middle test,
        // width allowing for max 3 tabs in one line.
        const fourTimes = `${test}${oeTab()}${test}${oeTab()}${test}${oeTab()}${test}${oeTab()}`;
        const content = `<p style="width: 121px;">${fourTimes}${test}[]${oeTab()}${fourTimes}</p>`;
        const { el, editor } = await setupEditor(content, {
            config: {
                direction: "rtl",
            },
        });
        expect(".odoo-editor-editable").toHaveAttribute("dir", "rtl");
        checkTabsAlignment(el);
        for (const char of test) {
            await insertText(editor, char);
            checkTabsAlignment(el);
        }
    });

    test("should update multiple tab widths on multiple lines with alphabet (RTL)", async () => {
        const test = "امتحان";
        // Like above, but with "abc" + "def" in the middle.
        const fourTimes = `${test}${oeTab()}${test}${oeTab()}${test}${oeTab()}${test}${oeTab()}`;
        const content = `<p style="width: 121px;">${fourTimes}abc[]${oeTab()}${fourTimes}</p>`;
        const { el, editor } = await setupEditor(content, {
            config: {
                direction: "rtl",
            },
        });
        expect(".odoo-editor-editable").toHaveAttribute("dir", "rtl");
        checkTabsAlignment(el);
        for (const char of "def") {
            await insertText(editor, char);
            checkTabsAlignment(el);
        }
    });

    test("should update multiple tab widths on multiple lines (LTR)", async () => {
        const test = "abc";
        // Nine times the test string separated by tabs, with the cursor at the middle test,
        // width allowing for max 3 tabs in one line.
        const fourTimes = `${test}${oeTab()}${test}${oeTab()}${test}${oeTab()}${test}${oeTab()}`;
        const content = `<p style="width: 121px;">${fourTimes}${test}[]${oeTab()}${fourTimes}</p>`;
        const { el, editor } = await setupEditor(content, {
            config: {
                direction: "ltr",
            },
        });
        expect(".odoo-editor-editable").toHaveAttribute("dir", "ltr");
        checkTabsAlignment(el, false);
        for (const char of test) {
            await insertText(editor, char);
            checkTabsAlignment(el, false);
        }
    });
});
