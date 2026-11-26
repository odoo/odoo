/** What is copied from the page, without the markers. */
import { describe, expect, test } from "@odoo/hoot";
import { queryAll, queryOne } from "@odoo/hoot-dom";
import { markup } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { markedText, resolvedTerm, startTranslateMode } from "./translate_mode_test_helpers";

describe.current.tags("desktop");

const SAVE = resolvedTerm("web", "Save", "Enregistrer");

test("what the code copies is without markers", async () => {
    await startTranslateMode("");
    await browser.navigator.clipboard.writeText(`${markedText(SAVE)} and more`);
    expect(await browser.navigator.clipboard.readText()).toBe("Enregistrer and more");
});

test("a selection is copied without its markers, or by the browser when it has none", async () => {
    await startTranslateMode(markup`<p>${markedText(SAVE)}</p><p>Plain text</p>`, {
        terms: [SAVE],
    });
    const [marked, plain] = queryAll("p");
    const copy = (paragraph) => {
        document.getSelection().selectAllChildren(paragraph);
        const ev = new ClipboardEvent("copy", {
            bubbles: true,
            cancelable: true,
            clipboardData: new DataTransfer(),
        });
        paragraph.dispatchEvent(ev);
        return ev;
    };
    const markedCopy = copy(marked);
    expect(markedCopy.defaultPrevented).toBe(true);
    expect(markedCopy.clipboardData.getData("text/plain")).toBe("Enregistrer");
    expect(markedCopy.clipboardData.getData("text/html")).toBe("Enregistrer");
    // Without markers, the browser keeps its own formatting.
    expect(copy(plain).defaultPrevented).toBe(false);
});

test("what the HTML editor sets when copying is without markers", async () => {
    await startTranslateMode(markup`<p>${markedText(SAVE)}</p>`, { terms: [SAVE] });
    const paragraph = queryOne("p");
    // The editor sets what is copied from its own selection, and prevents the default.
    paragraph.addEventListener("copy", (ev) => {
        ev.clipboardData.setData("text/plain", markedText(SAVE));
        ev.clipboardData.setData("text/html", `<b>${markedText(SAVE)}</b>`);
        ev.preventDefault();
    });
    const clipboardData = new DataTransfer();
    paragraph.dispatchEvent(
        new ClipboardEvent("copy", { bubbles: true, cancelable: true, clipboardData })
    );
    expect(clipboardData.getData("text/plain")).toBe("Enregistrer");
    expect(clipboardData.getData("text/html")).toBe("<b>Enregistrer</b>");
});

test("a text cut from a field is without markers, and removed from it", async () => {
    await startTranslateMode(markup`<textarea>${markedText(SAVE)} and more</textarea>`, {
        terms: [SAVE],
    });
    const textarea = queryOne("textarea");
    textarea.focus();
    textarea.setSelectionRange(0, textarea.value.indexOf(" and more"));
    const clipboardData = new DataTransfer();
    textarea.dispatchEvent(
        new ClipboardEvent("cut", { bubbles: true, cancelable: true, clipboardData })
    );
    expect(clipboardData.getData("text/plain")).toBe("Enregistrer");
    expect(textarea.value).toBe(" and more");
});
