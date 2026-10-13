import { AccessibilityPlugin } from "@html_editor/main/accessibility/accessibility_plugin";
import { Plugin } from "@html_editor/plugin";
import { withSequence } from "@html_editor/utils/resource";
import { describe, expect, test } from "@odoo/hoot";
import { click, press, queryAllTexts, waitFor } from "@odoo/hoot-dom";
import { animationFrame } from "@odoo/hoot-mock";
import { setupEditor } from "./_helpers/editor";

async function openAccessibilityDialog() {
    await press(["ctrl", "k"]);
    await click(await waitFor('.o_command span[title="Accessibility help"]'));
    await waitFor('.modal-title:contains("Accessibility help")');
}

class AccessibilityTestPlugin extends Plugin {
    static id = "accessibilityTest";
    /** @type {import("plugins").EditorResources} */
    resources = {
        user_commands: [
            { id: "commandA", title: "Test command A", run: () => {} },
            { id: "uncategorizedCommand", title: "Uncategorized command", run: () => {} },
        ],
        shortcut_categories: [withSequence(1, { id: "testA", name: "Test shortcuts A" })],
        shortcuts: [
            {
                categoryId: "testA",
                hotkey: "f6",
                commandId: "commandA",
            },
            { hotkey: "f7", commandId: "uncategorizedCommand" },
        ],
        shorthands: [
            {
                title: "Test shorthand A",
                literals: [":test-a", ":a"],
                commandId: "commandA",
            },
            { literals: [":default-title"], commandId: "commandA" },
        ],
    };
}

describe("Accessibility help", () => {
    test.tags("desktop");
    test("displays editor commands, their shortcuts, and shorthand literals", async () => {
        await setupEditor("<p>a[]</p>", {
            config: { includePlugins: [AccessibilityPlugin] },
        });
        await openAccessibilityDialog();
        expect('.modal-body h4:contains("Content editing keystrokes")').toHaveCount(1);
        expect('.modal-body h5:contains("Text formatting")').toHaveCount(1);
        expect('.modal-body tr:has(th:contains("Bold")) kbd:last').toHaveText("B");
        expect('.modal-body h4:contains("Shorthands")').toHaveCount(1);
        expect('.modal-body tr:has(th:contains("Heading 3")) code').toHaveText("###");
    });

    test.tags("desktop");
    test("only displays shortcuts with a registered category", async () => {
        await setupEditor("<p>a[]</p>", {
            config: { includePlugins: [AccessibilityPlugin, AccessibilityTestPlugin] },
        });
        await openAccessibilityDialog();
        expect('.modal-body th:contains("Test command A")').toHaveCount(2);
        expect('.modal-body th:contains("Test shorthand A")').toHaveCount(1);
        expect('.modal-body kbd:contains("F6")').toHaveCount(1);
        expect('.modal-body kbd:contains("F7")').toHaveCount(0);
        expect('.modal-body th:contains("Uncategorized command")').toHaveCount(0);
        expect(queryAllTexts('.modal-body tr:has(th:contains("Test shorthand A")) code')).toEqual([
            ":test-a",
            ":a",
        ]);
    });

    test.tags("desktop");
    test("omits checklist shortcuts and shorthands when checklists are disabled", async () => {
        await setupEditor("<p>a[]</p>", {
            config: { includePlugins: [AccessibilityPlugin], allowChecklist: false },
        });
        await openAccessibilityDialog();
        expect('.modal-body th:contains("Checklist")').toHaveCount(0);
    });

    test.tags("desktop");
    test("hides the command palette entry by default", async () => {
        await setupEditor("<p>a[]</p>");
        await press(["ctrl", "k"]);
        await animationFrame();
        expect('.o_command span[title="Accessibility help"]').toHaveCount(0);
    });
});
