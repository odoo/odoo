import { describe, expect, test } from "@odoo/hoot";
import { queryOne } from "@odoo/hoot-dom";
import { setupInteractionWhiteList, startInteractions } from "@web/../tests/public/helpers";
import { browser } from "@web/core/browser/browser";

setupInteractionWhiteList("html_editor.readonly_content");

describe.current.tags("interaction_dev");

function copySelection(startNode, startOffset, endNode, endOffset) {
    const range = new Range();
    range.setStart(startNode, startOffset);
    range.setEnd(endNode, endOffset);
    getSelection().removeAllRanges();
    getSelection().addRange(range);
    const clipboardData = new DataTransfer();
    queryOne(".o_readonly").dispatchEvent(
        new ClipboardEvent("copy", { bubbles: true, clipboardData })
    );
    return clipboardData;
}

describe("accessibility attributes", () => {
    test("applies the accessibility attributes set in the editor", async () => {
        await startInteractions(
            `<div class="o_readonly"><span data-oe-role="img" data-oe-aria-label="Logo">a</span></div>`
        );
        expect("span").toHaveAttribute("role", "img");
        expect("span").toHaveAttribute("aria-label", "Logo");
    });

    test("removes them when interactions stop", async () => {
        const { core } = await startInteractions(
            `<div class="o_readonly"><span data-oe-role="img" data-oe-aria-label="Logo">a</span></div>`
        );
        core.stopInteractions();
        expect("span").not.toHaveAttribute("role");
        expect("span").not.toHaveAttribute("aria-label");
    });
});

describe("links", () => {
    test("opens external links in a new tab", async () => {
        await startInteractions(
            `<div class="o_readonly"><a class="external" href="https://www.odoo.com">a</a></div>`
        );
        expect("a.external").toHaveAttribute("target", "_blank");
        expect("a.external").toHaveAttribute("rel", "noreferrer noopener");
    });

    test("does not change links to the website itself", async () => {
        await startInteractions(
            `<div class="o_readonly"><a class="relative" href="/odoo">a</a><a class="absolute" href="${browser.location.origin}/odoo">b</a></div>`
        );
        expect("a.relative").not.toHaveAttribute("target");
        expect("a.absolute").not.toHaveAttribute("target");
    });
});

describe("copy", () => {
    test("copies the selection with the editor's clipboard format", async () => {
        await startInteractions(
            `<div class="o_readonly"><p>before</p><p><strong>A</strong></p><p>after</p></div>`
        );
        const clipboardData = copySelection(
            queryOne("p:first-child"),
            1,
            queryOne("p:last-child"),
            0
        );

        expect(clipboardData.getData("text/plain").trim()).toBe("A");
        expect(clipboardData.getData("text/html")).toInclude("<strong>A</strong>");
        expect(clipboardData.getData("application/vnd.odoo.odoo-editor")).toBe(
            clipboardData.getData("text/html")
        );
    });

    test("shouldn't copy the rendered part of an embedded component as editor html", async () => {
        await startInteractions(
            `<div class="o_readonly"><div data-embedded="clipboard"><span>Clipboard</span><div data-embedded-editable="clipboardContent"><p>a</p></div></div></div>`
        );
        const clipboardData = copySelection(queryOne("span"), 0, queryOne("p"), 1);
        expect(clipboardData.types).not.toInclude("application/vnd.odoo.odoo-editor");
    });

    test("shouldn't copy a partially selected highlighted code block as editor html", async () => {
        await startInteractions(
            `<div class="o_readonly"><pre data-embedded="readonlySyntaxHighlighting"><span class="token keyword">def</span> <span class="token function">f</span></pre></div>`
        );
        const clipboardData = copySelection(queryOne(".keyword"), 0, queryOne(".function"), 1);
        expect(clipboardData.types).not.toInclude("application/vnd.odoo.odoo-editor");
    });

    test("should mark copied embedded components as requiring the embedded components plugin", async () => {
        await startInteractions(
            `<div class="o_readonly"><p>a</p><div data-embedded="clipboard"><span>Clipboard</span><div data-embedded-editable="clipboardContent"><p>b</p></div></div><pre data-embedded="readonlySyntaxHighlighting">c</pre></div>`
        );
        const clipboardData = copySelection(queryOne(".o_readonly"), 0, queryOne(".o_readonly"), 3);
        expect(clipboardData.getData("application/vnd.odoo.odoo-editor")).toBe(
            `<p>a</p><div data-embedded="clipboard" data-require-plugins="embeddedComponents"><span>Clipboard</span><div data-embedded-editable="clipboardContent"><p>b</p></div></div><pre data-embedded="readonlySyntaxHighlighting">c</pre>`
        );
    });
});
