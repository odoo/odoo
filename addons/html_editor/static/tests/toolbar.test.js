import { Editor } from "@html_editor/editor";
import { ImageCrop } from "@html_editor/main/media/image_crop";
import {
    DELAY_TOOLBAR_OPEN,
    DISABLED_NAMESPACE,
    ToolbarPlugin,
} from "@html_editor/main/toolbar/toolbar_plugin";
import { nodeSize } from "@html_editor/utils/position";
import { withSequence } from "@html_editor/utils/resource";
import {
    advanceTime,
    animationFrame,
    click,
    delay,
    describe,
    expect,
    freezeTime,
    keyDown,
    keyUp,
    manuallyDispatchProgrammaticEvent,
    mockUserAgent,
    pointerDown,
    pointerUp,
    press,
    queryAll,
    queryAllTexts,
    queryFirst,
    queryOne,
    test,
    tick,
    waitFor,
    waitForNone,
    waitUntil,
} from "@odoo/hoot";
import {
    contains,
    defineModels,
    fields,
    models,
    mountView,
    onRpc,
    patchTranslations,
    patchWithCleanup,
} from "@web/../tests/web_test_helpers";
import { queryAllAttributes } from "@odoo/hoot-dom";
import { OPEN_DELAY, SHOW_AFTER_DELAY } from "@web/core/tooltip/tooltip_plugin";
import { range } from "@web/core/utils/numbers";
import { fontSizeItems } from "../src/main/font/font_size_plugin";
import { Plugin } from "../src/plugin";
import { convertNumericToUnit, getCSSVariableValue, getHtmlStyle } from "../src/utils/formatting";
import { setupEditor } from "./_helpers/editor";
import { unformat } from "./_helpers/format";
import {
    firstClick,
    getContent,
    moveSelectionOutsideEditor,
    secondClick,
    setContent,
    setSelection,
    simulateDoubleClickSelect,
    simulateTripleClickSelect,
    thirdClick,
} from "./_helpers/selection";
import {
    expandToolbar,
    expectAccessibleLabels,
    expectConsistentAriaStates,
} from "./_helpers/toolbar";
import { TAB_WIDTH, oeTab } from "./_helpers/tabs";
import { expectElementCount } from "./_helpers/ui_expectations";
import { insertText } from "./_helpers/user_actions";
import { getIframeInput } from "./_helpers/iframe_input";
import { closestElement } from "@html_editor/utils/dom_traversal";

test.tags("desktop");
test("toolbar is only visible when selection is not collapsed in desktop", async () => {
    const { el } = await setupEditor("<p>test</p>");

    // set a non-collapsed selection to open toolbar
    await expectElementCount(".o-we-toolbar", 0);
    setContent(el, "<p>[test]</p>");
    await expectElementCount(".o-we-toolbar", 1);

    // set a collapsed selection to close toolbar
    setContent(el, "<p>test[]</p>");
    await expectElementCount(".o-we-toolbar", 0);
});
test.tags("desktop");
test("toolbar is only visible when selection is not empty in desktop", async () => {
    const { el } = await setupEditor("<h1>test</h1><p>text</p>");
    await expectElementCount(".o-we-toolbar", 0);
    setContent(el, "<h1>tes[t</h1><p>]text</p>");
    await expectElementCount(".o-we-toolbar", 1);
    // Set an empty selection to close toolbar.
    setContent(el, "<h1>test[</h1><p>]text</p>");
    await expectElementCount(".o-we-toolbar", 0);
});
test.tags("desktop");
test("toolbar is only visible when selection is not empty in desktop (2)", async () => {
    const { el } = await setupEditor("<h1>test</h1><p>some text</p>");
    await expectElementCount(".o-we-toolbar", 0);
    setContent(el, "<h1>test</h1><p>some[ ]text</p>");
    await expectElementCount(".o-we-toolbar", 1);
    // Set an empty selection to close toolbar.
    setContent(el, "<h1>test[</h1>]<p>some text</p>");
    await expectElementCount(".o-we-toolbar", 0);
});
test.tags("desktop");
test("toolbar is only visible when selection is not empty in desktop (3)", async () => {
    const { el } = await setupEditor("<h1>test</h1> <p> text</p>");
    await expectElementCount(".o-we-toolbar", 0);
    setContent(el, "<h1>tes[t</h1> <p> t]ext</p>");
    await expectElementCount(".o-we-toolbar", 1);
    // Set an empty selection to close toolbar.
    // The selection should be considered empty since it only contains invisible spaces.
    // Spaces used to format the html.
    setContent(el, "<h1>test</h1>[ <p> ]text</p>");
    await expectElementCount(".o-we-toolbar", 0);
});
test.tags("desktop");
test("toolbar is only visible when selection is not empty in desktop (4)", async () => {
    const { el } = await setupEditor(
        `<p>text
text2</p>`
    );
    await expectElementCount(".o-we-toolbar", 0);
    // a line break inside a block is considered as a space by the browser renderer
    setContent(
        el,
        `<p>text[
]text2</p>`
    );
    await expectElementCount(".o-we-toolbar", 1);
});
test.tags("desktop");
test("toolbar is only visible when selection is not empty in desktop (5)", async () => {
    const { el } = await setupEditor("<p>test <b> text</b></p>");
    await expectElementCount(".o-we-toolbar", 0);
    setContent(el, "<p>tes[t <b> t]ext</b></p>");
    await expectElementCount(".o-we-toolbar", 1);
    // Set a selection on spaces only.
    // The selection should NOT be considered empty since it contains one visible spaces.
    setContent(el, "<p>test[ <b> ]text</b></p>");
    await expectElementCount(".o-we-toolbar", 1);
});

test.tags("mobile");
test("toolbar is also visible when selection is collapsed in mobile", async () => {
    const { el } = await setupEditor("<p>test</p>");

    // set a non-collapsed selection to open toolbar
    await expectElementCount(".o-we-toolbar", 0);
    setContent(el, "<p>[test]</p>");
    await animationFrame();
    await expectElementCount(".o-we-toolbar", 1);

    setContent(el, "<p>test[]</p>");
    await animationFrame();
    await expectElementCount(".o-we-toolbar", 1);
});
test.tags("mobile");
test("toolbar is also visible when selection is empty in mobile", async () => {
    const { el } = await setupEditor("<h1>test</h1><p>text</p>");
    await expectElementCount(".o-we-toolbar", 0);
    setContent(el, "<h1>tes[t</h1><p>]text</p>");
    await animationFrame();
    await expectElementCount(".o-we-toolbar", 1);
    // Set an empty selection
    setContent(el, "<h1>test[</h1><p>]text</p>");
    await animationFrame();
    await expectElementCount(".o-we-toolbar", 1);
});

test.tags("mobile");
test("toolbar remains visible while a button tooltip is shown in mobile", async () => {
    const { el } = await setupEditor("<p>test</p>");
    setContent(el, "<p>[test]</p>");
    await animationFrame();
    await expectElementCount(".o-we-toolbar", 1);

    await pointerDown(".o-we-toolbar button[name='bold']");
    await advanceTime(SHOW_AFTER_DELAY);
    await advanceTime(OPEN_DELAY);
    expect(".o_popover[role=tooltip]").toHaveCount(1);
    expect(".o-toolbar-above-keyboard").toBeVisible();
    expect(".o-we-toolbar button[name='bold']").toBeVisible();
});

test("toolbar closes when selection leaves editor", async () => {
    const { el } = await setupEditor("<p>test</p>");
    setContent(el, "<p>[test]</p>");
    await waitFor(".o-we-toolbar");

    await click(document.body);
    moveSelectionOutsideEditor();
    await expectElementCount(".o-we-toolbar", 0);
});

test.tags("desktop");
test("Tab should move the focus between toolbar button groups", async () => {
    await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");

    await expandToolbar();
    const firstButtons = queryAll(".o-we-toolbar > .btn-group")
        .map((group) => group.querySelector("button:not([disabled])"))
        .filter(Boolean);
    expect(firstButtons.length).toBeGreaterThan(2);
    await press("Home");
    expect(firstButtons[0]).toBeFocused();

    for (let i = 1; i < firstButtons.length; i++) {
        await press("Tab");
        expect(firstButtons[i]).toBeFocused();
    }

    // Tab on last group should cycle back to first
    await press("Tab");
    expect(firstButtons[0]).toBeFocused();

    // Shift+Tab on first group should cycle back to last
    await press(["shift", "tab"]);
    expect(firstButtons.at(-1)).toBeFocused();

    // Shift+Tab from a button which is not the first of its group should go
    // to the first button of the previous group
    const secondGroupBtns = queryAll(".o-we-toolbar > .btn-group")
        .find((group) => group.contains(firstButtons[1]))
        .querySelectorAll("button:not([disabled])");
    expect(secondGroupBtns.length).toBeGreaterThan(1);
    await press("Tab");
    await press("Tab");
    expect(firstButtons[1]).toBeFocused();
    await press("ArrowRight");
    expect(secondGroupBtns[1]).toBeFocused();
    await press(["shift", "tab"]);
    expect(firstButtons[0]).toBeFocused();
});

test.tags("desktop");
test("Home and End should move the focus to the first and last toolbar buttons", async () => {
    await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");

    await expandToolbar();
    const toolbarBtns = queryAll(".o-we-toolbar button:not([disabled])");

    await press("End");
    expect(toolbarBtns.at(-1)).toBeFocused();
    await press("ArrowLeft");
    expect(toolbarBtns.at(-2)).toBeFocused();
    await press("Home");
    expect(toolbarBtns[0]).toBeFocused();
});

test("toolbar should have the toolbar role and a label", async () => {
    await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");
    expect(".o-we-toolbar").toHaveAttribute("role", "toolbar");
    expect(".o-we-toolbar").toHaveAttribute("aria-label", "HTML editor toolbar");
});

test("toolbar button groups should have the group role", async () => {
    await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");
    await expandToolbar();
    const groups = queryAll(".o-we-toolbar > .btn-group");
    expect(groups.length).toBeGreaterThan(1);
    for (const group of groups) {
        const groupId = group.dataset.groupId;
        expect(group).toHaveAttribute("role", "group");
        expect(!!groupId).toBe(true);
        expect(group).not.toHaveAttribute("name");
        // Only groups of several buttons are named, as the name of a single
        // button group would repeat the one of its button
        if (group.querySelectorAll(":scope > button, :scope > * > button").length > 1) {
            expect(!!group.getAttribute("aria-label")).toBe(true, {
                message: `"${groupId}" group should be named`,
            });
        } else {
            expect(group).not.toHaveAttribute("aria-label", undefined, {
                message: `"${groupId}" group should not be named`,
            });
        }
    }
    expect(".btn-group[data-group-id='decoration']").toHaveAttribute("aria-label", "Decoration");
});

test("toolbar separators between button groups should have the separator role", async () => {
    await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");
    const separators = queryAll(".o-we-toolbar > .o-we-toolbar-vertical-separator");
    expect(separators.length).toBeGreaterThan(1);
    // The first one is hidden, as it precedes the first button group
    expect(separators[0]).not.toHaveAttribute("role");
    for (const separator of separators.slice(1)) {
        expect(separator).toHaveAttribute("role", "separator");
        expect(separator).toHaveAttribute("aria-orientation", "vertical");
    }
});

test.tags("desktop");
test("focus should be trap in toolbar on arrow left/right keys", async () => {
    await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");

    await expandToolbar();
    const toolbarBtns = queryAll(".o-we-toolbar button:not([disabled])");
    await press("Home");
    expect(toolbarBtns[0]).toBeFocused();

    for (let i = 1; i < toolbarBtns.length; i++) {
        await press("ArrowRight");
        expect(toolbarBtns[i]).toBeFocused();
    }

    // ArrowRight on last button should cycle back to first
    await press("ArrowRight");
    expect(toolbarBtns[0]).toBeFocused();

    // ArrowLeft on first button should cycle back to last
    await press("ArrowLeft");
    expect(toolbarBtns[toolbarBtns.length - 1]).toBeFocused();
});

test.tags("desktop");
test("Alt+F should move focus to the first toolbar button when focus is not on the toolbar", async () => {
    const { el } = await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");
    expect(el).toBeFocused();

    // Alt + F should move focus to first toolbar button
    await press(["alt", "f"]);
    const toolbarBtns = queryAll(".o-we-toolbar button");
    expect(toolbarBtns[0]).toBeFocused();
});

test.tags("desktop");
test("Alt+F10 should move focus to the first toolbar button as an alias of Alt+F", async () => {
    const { el } = await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");
    expect(el).toBeFocused();

    await press(["alt", "f10"]);
    expect(queryAll(".o-we-toolbar button")[0]).toBeFocused();
});

test.tags("desktop");
test("pressing Alt should display the toolbar shortcut overlay", async () => {
    await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");

    await keyDown("alt");
    expect(".o-we-toolbar .o_web_hotkey_overlay").toHaveCount(1);
    expect(".o-we-toolbar .o_web_hotkey_overlay").toHaveText("F");
    await keyUp("alt");
    expect(".o_web_hotkey_overlay").toHaveCount(0);

    // No overlay once the focus is in the toolbar, as the shortcut is not
    // available there
    await press(["alt", "f"]);
    expect(".o-we-toolbar button[name='font_type']").toBeFocused();
    await keyDown("alt");
    expect(".o_web_hotkey_overlay").toHaveCount(0);
    await keyUp("alt");
});

test.tags("desktop");
test("should display the title of the focused toolbar button as a tooltip", async () => {
    const { el } = await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");
    await animationFrame();
    await expectElementCount(".o-tooltip", 0);

    await press(["alt", "f"]);
    expect(".o-we-toolbar button[name='font_type']").toBeFocused();
    await waitFor(".o-tooltip:contains('Select text style')");

    await press("ArrowRight");
    const focusedTitle = document.activeElement.title;
    expect(focusedTitle).not.toBe("Select text style");
    await waitFor(`.o-tooltip:contains('${focusedTitle}')`);
    await expectElementCount(".o-tooltip", 1);

    await press("Escape");
    expect(el).toBeFocused();
    await expectElementCount(".o-tooltip", 0);
});

test.tags("desktop");
test("should display the tooltip after a pointer released outside of the toolbar", async () => {
    await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");
    // Pressing a button, then releasing the pointer elsewhere
    await pointerDown(".o-we-toolbar button[name='bold']");
    await pointerUp(document.body);
    await press("Escape");
    // The next focus from the keyboard displays the tooltip
    await press(["alt", "f"]);
    expect(".o-we-toolbar button[name='font_type']").toBeFocused();
    await waitFor(".o-tooltip:contains('Select text style')");
});

test.tags("desktop");
test("should not display a tooltip when a toolbar button is focused by a click", async () => {
    await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");
    // The focus is given when the pointer is pressed, before the click (which
    // closes the tooltip anyway)
    await pointerDown(".o-we-toolbar button[name='font_type']");
    expect(".o-we-toolbar button[name='font_type']").toBeFocused();
    await animationFrame();
    await expectElementCount(".o-tooltip", 0);
    await pointerUp(".o-we-toolbar button[name='font_type']");
    await expectElementCount(".o_font_type_selector_menu", 1);
    await animationFrame();
    await expectElementCount(".o-tooltip", 0);
});

test.tags("desktop");
test("should display the title of the focused toolbar dropdown item as a tooltip", async () => {
    await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");
    await expandToolbar();

    await click("button[name='list_selector']");
    await expectElementCount(".o-we-toolbar-dropdown button[name='bulleted_list']", 1);
    await animationFrame();
    await expectElementCount(".o-tooltip", 0);

    await press("Tab");
    expect("button[name='bulleted_list']").toBeFocused();
    await waitFor(".o-tooltip:contains('Bulleted list')");

    await press("Tab");
    expect("button[name='numbered_list']").toBeFocused();
    await waitFor(".o-tooltip:contains('Numbered list')");
    await expectElementCount(".o-tooltip", 1);

    // Escape is not caught by the tooltip: it closes the dropdown and moves
    // the focus back to the toolbar button
    await press("Escape");
    await expectElementCount(".o-we-toolbar-dropdown", 0);
    expect("button[name='list_selector']").toBeFocused();
    await waitFor(".o-tooltip:contains('Toggle List')");
    await expectElementCount(".o-tooltip", 1);
});

test.tags("desktop");
test("should move focus from toolbar to editable on escape", async () => {
    const { el } = await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");

    // Escape should move focus to editable and keep selection intact
    await press("Escape");
    expect(getContent(el)).toBe("<p>[test]</p>");
    expect(el).toBeFocused();
});

test.tags("desktop");
test("activating a toggle button with the keyboard keeps the focus on it", async () => {
    const { el } = await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");

    const focusToolbarButton = async (name) => {
        await press(["alt", "f"]);
        const buttonCount = queryAll(".o-we-toolbar button").length;
        for (let i = 0; i < buttonCount; i++) {
            if (document.activeElement.getAttribute("name") === name) {
                break;
            }
            await press("ArrowRight");
        }
        expect(`.o-we-toolbar button[name='${name}']`).toBeFocused();
    };

    // Keyboard: the toggle button keeps the focus, so that its new state is
    // announced by screen readers
    await focusToolbarButton("bold");
    await press("Enter");
    await waitFor(".o-we-toolbar button[name='bold'][aria-pressed='true']");
    expect(".o-we-toolbar button[name='bold']").toBeFocused();
    expect(getContent(el)).toBe("<p><strong>[test]</strong></p>");

    // Pointer: the focus goes back to the editable
    await click(".o-we-toolbar button[name='bold']");
    await waitFor(".o-we-toolbar button[name='bold'][aria-pressed='false']");
    expect(el).toBeFocused();

    // Keyboard on a button which is not a toggle: the focus goes back to the
    // editable
    await press(["ctrl", "b"]);
    await waitFor(".o-we-toolbar button[name='bold'][aria-pressed='true']");
    await expandToolbar();
    await focusToolbarButton("remove_format");
    await press("Enter");
    await animationFrame();
    expect(el).toBeFocused();
});

test("clicking a toolbar button restores the focus to the editable", async () => {
    class TestPlugin extends Plugin {
        static id = "TestPlugin";
        resources = {
            user_commands: { id: "test_cmd", run: () => null },
            toolbar_groups: withSequence(24, { id: "test_group" }),
            toolbar_items: [
                {
                    id: "test_btn",
                    groupId: "test_group",
                    commandId: "test_cmd",
                    description: "Test Button",
                    icon: "square",
                    namespaces: ["compact", "expanded"],
                },
            ],
        };
    }
    const { el } = await setupEditor("<p>[test]</p>", {
        config: { includePlugins: [TestPlugin] },
    });
    await contains(".o-we-toolbar .btn[name='test_btn']").click();
    expect(el).toBeFocused();
});

test("a toolbar button with opensUi does not restore the focus to the editable", async () => {
    class TestPlugin extends Plugin {
        static id = "TestPlugin";
        resources = {
            user_commands: { id: "test_cmd", run: () => null },
            toolbar_groups: withSequence(24, { id: "test_group" }),
            toolbar_items: [
                {
                    id: "test_btn",
                    groupId: "test_group",
                    commandId: "test_cmd",
                    description: "Test Button",
                    icon: "square",
                    namespaces: ["compact", "expanded"],
                    opensUi: true,
                },
            ],
        };
    }
    const { el } = await setupEditor("<p>[test]</p>", {
        config: { includePlugins: [TestPlugin] },
    });
    await contains(".o-we-toolbar .btn[name='test_btn']").click();
    expect(el).not.toBeFocused();
    expect(".o-we-toolbar .btn[name='test_btn']").toBeFocused();
});

test.tags("desktop");
test("expanding toolbar from table cell selection should focus the first new button", async () => {
    const contentBefore = unformat(`
        <table class="table table-bordered o_table">
            <tbody>
                <tr>
                    <td><p>[<br></p></td>
                    <td><p>]<br></p></td>
                </tr>
                <tr>
                    <td><p><br></p></td>
                    <td><p><br></p></td>
                </tr>
            </tbody>
        </table>
    `);
    await setupEditor(contentBefore);
    await waitFor(".o-we-toolbar");

    expect(".o-we-toolbar").toHaveAttribute("data-namespace", "table");
    const buttonsBefore = new Set(queryAll(".o-we-toolbar button"));
    await expandToolbar();

    expect(".o-we-toolbar").toHaveAttribute("data-namespace", "expanded");
    const newButtons = queryAll(".o-we-toolbar button:not([disabled])").filter(
        (button) => !buttonsBefore.has(button)
    );
    expect(newButtons.length).toBeGreaterThan(0);
    expect(newButtons[0]).toBeFocused();
});

test.tags("desktop");
test("opening a toolbar dropdown with the keyboard should focus its active item", async () => {
    const { el } = await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");
    await expandToolbar();
    const focusToolbarButton = async (name) => {
        await press("Home");
        const buttonCount = queryAll(".o-we-toolbar button").length;
        for (let i = 0; i < buttonCount; i++) {
            if (document.activeElement.getAttribute("name") === name) {
                break;
            }
            await press("ArrowRight");
        }
        expect(`.o-we-toolbar button[name='${name}']`).toBeFocused();
    };

    // With an active item (left alignment): it gets the focus, its preview
    // does not change the content
    await focusToolbarButton("text_align");
    await press("Enter");
    await waitFor(".o-we-toolbar-dropdown .o-dropdown-item.active:focus");
    expect(getContent(el)).toBe("<p>[test]</p>");
    await press("Escape");
    await expectElementCount(".o-we-toolbar-dropdown", 0);
    expect(".o-we-toolbar button[name='text_align']").toBeFocused();

    // Without active item (no list): the focus stays on the toggle, and its
    // tooltip is closed
    await focusToolbarButton("list_selector");
    await waitFor(".o-tooltip");
    await press("Enter");
    await waitFor(".o-we-toolbar-dropdown");
    expect(".o-we-toolbar button[name='list_selector']").toBeFocused();
    await expectElementCount(".o-tooltip", 0);
    expect(getContent(el)).toBe("<p>[test]</p>");
});

test.tags("desktop");
test("opening a dropdown with the keyboard after a pointer released outside of its button should focus its active item", async () => {
    await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");
    await expandToolbar();
    // Pressing the dropdown button, then releasing the pointer elsewhere: no
    // click, the dropdown stays closed
    await pointerDown(".o-we-toolbar button[name='text_align']");
    await pointerUp(document.body);
    await animationFrame();
    await expectElementCount(".o-we-toolbar-dropdown", 0);
    expect(".o-we-toolbar button[name='text_align']").toBeFocused();
    await press("Enter");
    await waitFor(".o-we-toolbar-dropdown .o-dropdown-item.active:focus");
});

test.tags("desktop");
test("opening a table border dropdown with the keyboard should focus its active item", async () => {
    await setupEditor(
        unformat(`
            <table class="table table-bordered o_table">
                <tbody>
                    <tr>
                        <td><p>[a<br></p></td><td><p>b]<br></p></td>
                    </tr>
                </tbody>
            </table>`)
    );
    await waitFor(".o-we-toolbar");
    for (const name of ["table_border_width", "table_border_style"]) {
        await press(["alt", "f"]);
        const buttonCount = queryAll(".o-we-toolbar button").length;
        for (let i = 0; i < buttonCount; i++) {
            if (document.activeElement.getAttribute("name") === name) {
                break;
            }
            await press("ArrowRight");
        }
        expect(`.o-we-toolbar button[name='${name}']`).toBeFocused();
        await press("Enter");
        await waitFor(".o-we-toolbar-dropdown .o-dropdown-item.active:focus");
        await press("Escape");
        await expectElementCount(".o-we-toolbar-dropdown", 0);
        expect(`.o-we-toolbar button[name='${name}']`).toBeFocused();
        await press("Escape");
    }
});

test.tags("desktop");
test("expanding the text toolbar should focus the first new button", async () => {
    await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");
    const buttonsBefore = new Set(queryAll(".o-we-toolbar button"));

    await expandToolbar();
    const buttons = queryAll(".o-we-toolbar button:not([disabled])");
    const newButtons = buttons.filter((button) => !buttonsBefore.has(button));
    // The buttons displayed before expanding are kept, so that the first new
    // button is not the first button of the toolbar
    expect(newButtons.length).toBeGreaterThan(0);
    expect(buttons[0]).not.toBe(newButtons[0]);
    expect(newButtons[0]).toBeFocused();
});

test.tags("desktop");
test("selecting table cells containing text and an image shows the table toolbar", async () => {
    await setupEditor(
        unformat(`
            <table class="table table-bordered o_table">
                <tbody>
                    <tr>
                        <td><p>[ab</p></td>
                        <td><p><img class="img-fluid" src="/web/static/img/logo.png">]</p></td>
                    </tr>
                </tbody>
            </table>
        `)
    );
    await waitFor(".o-we-toolbar");
    expect(".o-we-toolbar").toHaveAttribute("data-namespace", "table");
});

test.tags("desktop");
test("pressing Escape closes dropdown and returns focus to dropdown button, then editable", async () => {
    const { el } = await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");

    await click("button[name='font_type']");
    await expectElementCount(".o_font_type_selector_menu", 1);

    // Closes dropdown and move focus to the parent button
    await press("Escape");
    await expectElementCount(".o_font_type_selector_menu", 0);
    expect(queryOne("button[name='font_type']")).toBeFocused();

    // Move focus from toolbar to editbale
    await press("Escape");
    expect(el).toBeFocused();
});

test("toolbar works: can format bold", async () => {
    const { el } = await setupEditor("<p>test</p>");
    expect(getContent(el)).toBe("<p>test</p>");

    // set selection to open toolbar
    await expectElementCount(".o-we-toolbar", 0);
    setContent(el, "<p>[test]</p>");
    await waitFor(".o-we-toolbar");

    // click on toggle bold
    await contains(".btn[name='bold']").click();
    expect(getContent(el)).toBe("<p><strong>[test]</strong></p>");
});

test.tags("desktop");
test("bold shortcut should work when focus is on a toolbar button", async () => {
    const { el } = await setupEditor("<p>test</p>");
    expect(getContent(el)).toBe("<p>test</p>");

    // set selection to open toolbar
    await expectElementCount(".o-we-toolbar", 0);
    setContent(el, "<p>[test]</p>");
    await expectElementCount(".o-we-toolbar", 1);

    // Move focus to toolbar button by pressing Alt + F
    await press(["alt", "f"]);
    expect(queryOne(".o-we-toolbar button[name='font_type']")).toBeFocused();

    // Format bold shortcut operation should be performed
    await press(["ctrl", "b"]);
    expect(getContent(el)).toBe("<p><strong>[test]</strong></p>");
});

test.tags("iframe");
test("toolbar in an iframe works: can format bold", async () => {
    const { el } = await setupEditor("<p>test</p>", { props: { iframe: true } });
    expect("iframe").toHaveCount(1);
    expect(getContent(el)).toBe("<p>test</p>");

    // set selection to open toolbar
    await expectElementCount(".o-we-toolbar", 0);
    setContent(el, "<p>[test]</p>");
    await waitFor(".o-we-toolbar");

    // click on toggle bold
    await contains(".btn[name='bold']").click();
    expect(getContent(el)).toBe("<p><strong>[test]</strong></p>");
});

test("toolbar buttons react to selection change", async () => {
    const { el } = await setupEditor("<p>test some text</p>");

    // set selection to open toolbar
    setContent(el, "<p>[test] some text</p>");
    await expandToolbar();

    // check that bold button is not active
    expect(".btn[name='bold']").not.toHaveClass("active");
    // check that remove format buton isdisabled and have correct title
    expect(".btn[name='remove_format']").toHaveAttribute("disabled");
    expect(".btn[name='remove_format']").toHaveAttribute("title", "Selection has no format");

    // click on toggle bold
    await contains(".btn[name='bold']").click();
    await waitFor(".btn[name='bold'].active");
    expect(getContent(el)).toBe("<p><strong>[test]</strong> some text</p>");
    expect(".btn[name='bold']").toHaveClass("active");
    expect(".btn[name='remove_format']").not.toHaveAttribute("disabled");
    expect(".btn[name='remove_format']").toHaveAttribute("title", "Remove Format (Ctrl + Space)");

    // set selection where text is not bold
    setContent(el, "<p><strong>test</strong> some [text]</p>");
    await waitFor(".btn[name='bold']:not(.active)");
    expect(".btn[name='bold']").not.toHaveClass("active");

    // set selection again where text is bold
    setContent(el, "<p><strong>[test]</strong> some text</p>");
    await waitFor(".btn[name='bold'].active");
    expect(".btn[name='bold']").toHaveClass("active");
});

test("toolbar buttons react to selection change (2)", async () => {
    const { el } = await setupEditor("<p><strong>test [some]</strong> some text</p>");

    await waitFor(".o-we-toolbar");
    expect(".btn[name='bold']").toHaveClass("active");

    // extends selection to include non-bold text
    setContent(el, "<p><strong>test [some</strong> some] text</p>");
    // @todo @phoenix: investigate why waiting for animation frame is (sometimes) not enough
    await waitFor(".btn[name='bold']:not(.active)");
    expect(".btn[name='bold']").not.toHaveClass("active");

    // change selection to come back into bold text
    setContent(el, "<p><strong>test [so]me</strong> some text</p>");
    await waitFor(".btn[name='bold'].active");
    expect(".btn[name='bold']").toHaveClass("active");
});

test("toolbar list buttons react to selection change", async () => {
    const { el } = await setupEditor("<ul><li>[abc]</li></ul>");

    await expandToolbar();
    // Open list dropdown and check active state of list types
    click(".btn[name='list_selector'].dropdown-toggle");
    await waitFor(".btn[name='list_selector'].dropdown-toggle.show");

    expect(".btn[name='bulleted_list']").toHaveClass("active");
    expect(".btn[name='numbered_list']").not.toHaveClass("active");
    expect(".btn[name='checklist']").not.toHaveClass("active");

    // Toggle to numbered list, dropdown should be closed
    await click(".btn[name='numbered_list']");
    await waitForNone(".btn[name='list_selector'].dropdown-toggle.show");
    expectElementCount(".dropdown-menu:has(button[name='bulleted_list'])", 0);
    expect(getContent(el)).toBe("<ol><li>[abc]</li></ol>");

    // Open dropdown again and check if active state is correct after toggling list type
    click(".btn[name='list_selector'].dropdown-toggle");
    await waitFor(".btn[name='list_selector'].dropdown-toggle.show");
    expect(".btn[name='bulleted_list']").not.toHaveClass("active");
    expect(".btn[name='numbered_list']").toHaveClass("active");
    expect(".btn[name='checklist']").not.toHaveClass("active");

    // Toggle to checklist, dropdown should be closed
    await click(".btn[name='checklist']");
    await waitForNone(".btn[name='list_selector'].dropdown-toggle.show");
    expectElementCount(".dropdown-menu:has(button[name='bulleted_list'])", 0);
    expect(getContent(el)).toBe('<ul class="o_checklist"><li>[abc]</li></ul>');

    // Open dropdown again and check if active state is correct after toggling list type
    click(".btn[name='list_selector'].dropdown-toggle");
    await waitFor(".btn[name='list_selector'].dropdown-toggle.show");
    expect(".btn[name='bulleted_list']").not.toHaveClass("active");
    expect(".btn[name='numbered_list']").not.toHaveClass("active");
    expect(".btn[name='checklist']").toHaveClass("active");

    // Toggle list off, dropdown should be closed
    await click(".btn[name='checklist']");
    await waitForNone(".btn[name='list_selector'].dropdown-toggle.show");
    expectElementCount(".dropdown-menu:has(button[name='bulleted_list'])", 0);
    expect(getContent(el)).toBe("<p>[abc]</p>");

    // Open dropdown again and check if active state is correct after toggling list type
    click(".btn[name='list_selector'].dropdown-toggle");
    await waitFor(".btn[name='list_selector'].dropdown-toggle.show");
    expect(".btn[name='bulleted_list']").not.toHaveClass("active");
    expect(".btn[name='numbered_list']").not.toHaveClass("active");
    expect(".btn[name='checklist']").not.toHaveClass("active");
});

test("toolbar link buttons react to selection change", async () => {
    const { el } = await setupEditor("<p>th[is is a] <a>link</a> test!</p>");

    await waitFor(".o-we-toolbar");
    expect(".btn[name='link']").toHaveCount(1);
    expect(".btn[name='link']").not.toHaveClass("active");
    expect(".btn[name='unlink']").toHaveCount(0);

    setContent(el, "<p>th[is is a <a>li]nk</a> test!</p>");
    await waitFor(".btn[name='link'].active");
    expect(".btn[name='link']").toHaveCount(1);
    expect(".btn[name='link']").toHaveClass("active");
    expect(".btn[name='unlink']").toHaveCount(1);

    setContent(el, "<p>th[is is a <a>link</a> tes]t!</p>");
    await waitFor(".btn[name='link']:not(.active)");
    expect(".btn[name='link']").toHaveCount(1);
    expect(".btn[name='link']").not.toHaveClass("active");
    expect(".btn[name='unlink']").toHaveCount(1);
});

test.tags("desktop");
test("move focus in list dropdown on Tab, Escape returns focus to dropdown button, then editable", async () => {
    const { el } = await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");
    await expandToolbar();

    await click("button[name='list_selector']");
    await expectElementCount(".o-we-toolbar-dropdown button[name='bulleted_list']", 1);

    await press("Tab");
    expect(queryOne("button[name='bulleted_list']")).toBeFocused();
    await press("Tab");
    expect(queryOne("button[name='numbered_list']")).toBeFocused();
    await press("Tab");
    expect(queryOne("button[name='checklist']")).toBeFocused();
    await press("Tab");
    expect(queryOne("button[name='bulleted_list']")).toBeFocused();

    // Closes dropdown and move focus to the toolbar list button
    await press("Escape");
    await expectElementCount(".o-we-toolbar-dropdown button[name='bulleted_list']", 0);
    expect(queryOne("button[name='list_selector']")).toBeFocused();

    // Move focus from toolbar to editbale
    await press("Escape");
    expect(el).toBeFocused();
});

test("toolbar unlink button should be disabled when link is unremovable", async () => {
    await setupEditor('<p>a<a class="oe_unremovable" href="http://test.test/">bc[d]</a>e</p>');
    await waitFor(".o-we-toolbar");
    expect(".btn[name='link']").toHaveCount(1);
    expect(".btn[name='link']").toHaveClass("active");
    expect(".btn[name='unlink']").toHaveCount(1);
    expect(".btn[name='unlink']").toHaveClass("disabled");
});

test("toolbar format buttons should react to format change", async () => {
    await setupEditor(
        `<div class="o-paragraph">[\ufeff<a href="http://test.com">\ufefftest.com\ufeff</a>\ufeff&nbsp;]</div>`
    );
    await waitFor(".o-we-toolbar");
    expect(".btn[name='bold']").not.toHaveClass("active");
    await contains(".btn[name='bold']").click();
    await animationFrame();
    expect(".btn[name='bold']").toHaveClass("active");
});

test("toolbar format buttons should react to format change across blocks (with whitespace)", async () => {
    await setupEditor(`
        <p>[abc</p>
        <p>def]</p>
        `);
    await waitFor(".o-we-toolbar");
    expect(".btn[name='bold']").not.toHaveClass("active");
    await contains(".btn[name='bold']").click();
    await animationFrame();
    expect(".btn[name='bold']").toHaveClass("active");
});

test("toolbar disable link button when selection cross blocks", async () => {
    await setupEditor("<div>[<div>a<p>b</p></div>]</div>");
    await waitFor(".o-we-toolbar");
    expect(".btn[name='link']").toHaveClass("disabled");
});

test("toolbar disable link button when table cells are selected", async () => {
    await setupEditor(`
        <table class="table table-bordered o_table">
            <tbody>
                <tr>
                    <td><p>[<br></p></td>
                    <td><p><br></p></td>
                </tr>
                <tr>
                    <td><p>]<br></p></td>
                    <td><p><br></p></td>
                </tr>
            </tbody>
        </table>
    `);
    await expandToolbar();
    expect(".btn[name='link']").toHaveClass("disabled");
});

test("toolbar enable link button when selection has only link", async () => {
    await setupEditor(`<p>[<a href="test.com">test.com</a>]</p>`);

    await waitFor(".o-we-toolbar");
    expect(".btn[name='link']").not.toHaveClass("disabled");
});

test("toolbar works: can select font", async () => {
    const { el } = await setupEditor("<p>test</p>");
    expect(getContent(el)).toBe("<p>test</p>");

    // set selection to open toolbar
    await expectElementCount(".o-we-toolbar", 0);
    setContent(el, "<p>[test]</p>");
    await waitFor(".o-we-toolbar");
    expect(".o-we-toolbar .btn[name='font_type']").toHaveText("Paragraph");

    await contains(".o-we-toolbar [name='font_type'].dropdown-toggle").click();
    await contains(".o_font_type_selector_menu .dropdown-item:contains('Header 2')").click();
    expect(getContent(el)).toBe("<h2>[test]</h2>");
    expect(".o-we-toolbar .btn[name='font_type']").toHaveText("Header 2");
});

test("toolbar works: show the right font name", async () => {
    const { editor } = await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");
    const items = editor.getResource("font_type_items");
    for (const item of items) {
        await contains(".o-we-toolbar [name='font_type'].dropdown-toggle").click();
        await animationFrame();
        const name = item.name.toString();
        let selector = `.o_font_type_selector_menu .dropdown-item:contains('${name}')`;
        for (const tempItem of items) {
            // we need to exclude the font names which have the current name as a substring.
            if (tempItem === item) {
                continue;
            }
            const tempItemName = tempItem.name.toString();
            if (tempItemName.includes(name)) {
                selector += `:not(:contains(${tempItemName}))`;
            }
        }
        await contains(selector).click();
        await animationFrame();
        expect(".o-we-toolbar .btn[name='font_type']").toHaveText(name);
    }
});

test("toolbar works: show the right font name after undo", async () => {
    const { el } = await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");
    expect(".o-we-toolbar .btn[name='font_type']").toHaveText("Paragraph");

    await contains(".o-we-toolbar [name='font_type'].dropdown-toggle").click();
    await contains(".o_font_type_selector_menu .dropdown-item:contains('Header 2')").click();
    expect(getContent(el)).toBe("<h2>[test]</h2>");
    expect(".o-we-toolbar .btn[name='font_type']").toHaveText("Header 2");
    await press(["ctrl", "z"]);
    await animationFrame();
    expect(getContent(el)).toBe("<p>[test]</p>");
    expect(".o-we-toolbar .btn[name='font_type']").toHaveText("Paragraph");
    await press(["ctrl", "y"]);
    await animationFrame();
    expect(getContent(el)).toBe("<h2>[test]</h2>");
    expect(".o-we-toolbar .btn[name='font_type']").toHaveText("Header 2");
});

test.tags("mobile");
test("toolbar dropdown in a bottom sheet gives the focus back to the editable", async () => {
    const { el } = await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");
    el.focus();
    expect(document.activeElement).toBe(el);

    // Native click: like a tap on iOS, it does not move the focus to the
    // button, so the editable still has it when the bottom sheet opens.
    queryOne(".o-we-toolbar [name='font_type'].dropdown-toggle").click();
    await waitFor(".o_bottom_sheet .o_font_type_selector_menu .dropdown-item");
    await animationFrame();
    expect(document.activeElement).not.toBe(el);

    await contains(".o_font_type_selector_menu .dropdown-item:contains('Header 2')").click();
    await waitForNone(".o_bottom_sheet");
    await animationFrame();
    expect(getContent(el)).toBe("<h2>[test]</h2>");
    expect(document.activeElement).toBe(el);
    expect(document.hasFocus()).toBe(true);
});

test.tags("mobile");
test("toolbar dropdown in a bottom sheet hides the selection widgets but keeps the selection", async () => {
    const { el } = await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");
    el.focus();

    queryOne(".o-we-toolbar [name='font_type'].dropdown-toggle").click();
    await waitFor(".o_bottom_sheet .o_font_type_selector_menu .dropdown-item");
    // To hide the selection widgets of the OS, the input of the hidden iframe
    // is focused, then removed once the focus is given back to the document.
    const iframe = queryOne(".o_bottom_sheet iframe");
    await waitUntil(
        () =>
            iframe.contentWindow?.location.href === "about:srcdoc" &&
            iframe.contentDocument.readyState === "complete" &&
            !iframe.contentDocument.querySelector("input")
    );
    expect(getContent(el)).toBe("<p>[test]</p>");
    expect(document.hasFocus()).toBe(true);
});

test("toolbar works: can select font size", async () => {
    const { el } = await setupEditor("<p>test</p>");
    expect(getContent(el)).toBe("<p>test</p>");
    const style = getHtmlStyle(document);
    const getFontSizeFromVar = (cssVar) => {
        const strValue = getCSSVariableValue(cssVar, style);
        const remValue = parseFloat(strValue);
        const pxValue = convertNumericToUnit(remValue, "rem", "px", style);
        return Math.round(pxValue);
    };

    // set selection to open toolbar
    await expectElementCount(".o-we-toolbar", 0);
    setContent(el, "<p>[test]</p>");
    await waitFor(".o-we-toolbar");
    const fontSizeInputEl = await getIframeInput(
        ".o-we-toolbar [name='font_size'] iframe.o_font_size_selector_iframe",
        "input[name='font_size_input']"
    );
    expect(fontSizeInputEl).toHaveValue(getFontSizeFromVar("body-font-size"));

    await contains(".o-we-toolbar [name='font_size'].dropdown-toggle").click();
    const sizes = [...new Set(fontSizeItems.map((item) => getFontSizeFromVar(item.variableName)))]
        .sort((a, b) => a - b)
        .map(String);
    expect(queryAllTexts(".o_font_size_selector_menu .dropdown-item")).toEqual([...sizes]);
    const h1Size = getFontSizeFromVar("h1-font-size");
    await contains(`.o_font_size_selector_menu .dropdown-item:contains('${h1Size}')`).click();
    expect(getContent(el)).toBe(`<p><span class="h1-fs">[test]</span></p>`);
    expect(fontSizeInputEl).toHaveValue(h1Size);
    await contains(".o-we-toolbar [name='font_size'].dropdown-toggle").click();
    const oSmallSize = getFontSizeFromVar("small-font-size");
    await contains(`.o_font_size_selector_menu .dropdown-item:contains('${oSmallSize}')`).click();
    expect(getContent(el)).toBe(`<p><span class="o_small-fs">[test]</span></p>`);
    expect(fontSizeInputEl).toHaveValue(oSmallSize);
});

test("toolbar works: change font size correctly when closest block element has already font size class", async () => {
    const { el } = await setupEditor(`<h2 class="h3-fs">abc <strong>def [ghi]</strong></h2>`);
    const style = getHtmlStyle(document);
    const getFontSizeFromVar = (cssVar) => {
        const strValue = getCSSVariableValue(cssVar, style);
        const remValue = parseFloat(strValue);
        const pxValue = convertNumericToUnit(remValue, "rem", "px", style);
        return Math.round(pxValue);
    };

    await waitFor(".o-we-toolbar");
    const fontSizeInputEl = await getIframeInput(
        ".o-we-toolbar [name='font_size'] iframe.o_font_size_selector_iframe",
        "input[name='font_size_input']"
    );
    expect(fontSizeInputEl).toHaveValue(getFontSizeFromVar("h3-font-size"));

    await contains(".o-we-toolbar [name='font_size'].dropdown-toggle").click();
    const sizes = [...new Set(fontSizeItems.map((item) => getFontSizeFromVar(item.variableName)))]
        .sort((a, b) => a - b)
        .map(String);
    expect(queryAllTexts(".o_font_size_selector_menu .dropdown-item")).toEqual([...sizes]);
    const h1Size = getFontSizeFromVar("h1-font-size");
    await contains(`.o_font_size_selector_menu .dropdown-item:contains('${h1Size}')`).click();
    expect(getContent(el)).toBe(
        `<h2 class="h3-fs">abc <strong>def </strong><span class="h1-fs"><strong>[ghi]</strong></span></h2>`
    );
    expect(fontSizeInputEl).toHaveValue(h1Size);
});

test("toolbar font size selector reflects heading size after remove format", async () => {
    const { el } = await setupEditor(`<h2 class="display-3-fs">[heading 2]</h2>`);
    await expandToolbar();
    const style = getHtmlStyle(document);
    const getFontSizeFromVar = (cssVar) => {
        const strValue = getCSSVariableValue(cssVar, style);
        const remValue = parseFloat(strValue);
        const pxValue = convertNumericToUnit(remValue, "rem", "px", style);
        return Math.round(pxValue);
    };
    await waitFor(".o-we-toolbar");
    const inputEl = await getIframeInput(
        ".o-we-toolbar [name='font_size'] iframe.o_font_size_selector_iframe",
        "input[name='font_size_input']"
    );
    expect(inputEl).toHaveValue(getFontSizeFromVar("display-3-font-size"));

    await click(".btn[name='remove_format']");
    await animationFrame();

    expect(getContent(el)).toBe(`<h2>[heading 2]</h2>`);
    expect(inputEl).toHaveValue(getFontSizeFromVar("h2-font-size"));
});

test("toolbar font size selector reflects default size with o_default_font_size class", async () => {
    await setupEditor(
        '<p class="display-3-fs">abc <span class="o_default_font_size">[def]</span> ghi</p>'
    );
    await expandToolbar();
    const style = getHtmlStyle(document);
    const getFontSizeFromVar = (cssVar) => {
        const strValue = getCSSVariableValue(cssVar, style);
        const remValue = parseFloat(strValue);
        const pxValue = convertNumericToUnit(remValue, "rem", "px", style);
        return Math.round(pxValue);
    };
    await waitFor(".o-we-toolbar");
    const inputEl = await getIframeInput(
        ".o-we-toolbar [name='font_size'] iframe.o_font_size_selector_iframe",
        "input[name='font_size_input']"
    );
    expect(inputEl).toHaveValue(getFontSizeFromVar("font-size-base"));
});

test("toolbar works: apply custom font size on a selection inside block default class", async () => {
    const { el } = await setupEditor(
        '<h2 class="display-3-fs">abc <span class="h2">d[e]f</span> ghi</h2>'
    );
    await expandToolbar();
    await contains(".o-we-toolbar [name='font_size'].dropdown-toggle").click();
    const style = getHtmlStyle(document);
    const getFontSizeFromVar = (cssVar) => {
        const strValue = getCSSVariableValue(cssVar, style);
        const remValue = parseFloat(strValue);
        const pxValue = convertNumericToUnit(remValue, "rem", "px", style);
        return Math.round(pxValue);
    };
    const h1Size = getFontSizeFromVar("h1-font-size").toString();
    await contains(`.o_font_size_selector_menu .dropdown-item:contains('${h1Size}')`).click();
    expect(getContent(el)).toBe(
        '<h2 class="display-3-fs">abc <span class="h2">d<span class="h1-fs">[e]</span>f</span> ghi</h2>'
    );
});

test("toolbar works: show the correct text alignment", async () => {
    const { el } = await setupEditor("<p>[test</p><p>]<br></p>");
    await expandToolbar();
    expect("button[name='text_align']").toHaveCount(1);
    expect("button[name='text_align'] span").toHaveInnerHTML(
        `<i class="oi" aria-hidden="true" data-icon="format_align_left"> </i>`
    );
    await click("button[name='text_align']");
    await contains(".o-we-toolbar-dropdown .btn[data-icon='format_align_right']").click();
    expect(getContent(el)).toBe(`<p style="text-align: end;">[test</p><p>]<br></p>`);
    expect("button[name='text_align'] span").toHaveInnerHTML(
        `<i class="oi" aria-hidden="true" data-icon="format_align_right"> </i>`
    );
});

test("toolbar works: show the correct text alignment after undo/redo", async () => {
    const { el } = await setupEditor("<p>[test]</p>");
    await expandToolbar();
    expect("button[name='text_align']").toHaveCount(1);
    expect("button[name='text_align'] span").toHaveInnerHTML(
        `<i class="oi" aria-hidden="true" data-icon="format_align_left"> </i>`
    );
    await click("button[name='text_align']");
    await contains(".o-we-toolbar-dropdown .btn[data-icon='format_align_center']").click();
    expect(getContent(el)).toBe(`<p style="text-align: center;">[test]</p>`);
    expect("button[name='text_align'] span").toHaveInnerHTML(
        `<i class="oi" aria-hidden="true" data-icon="format_align_center"> </i>`
    );
    await press(["ctrl", "z"]);
    await animationFrame();
    expect(getContent(el)).toBe(`<p>[test]</p>`);
    expect("button[name='text_align'] span").toHaveInnerHTML(
        `<i class="oi" aria-hidden="true" data-icon="format_align_left"> </i>`
    );
    await press(["ctrl", "y"]);
    await animationFrame();
    expect(getContent(el)).toBe(`<p style="text-align: center;">[test]</p>`);
    expect("button[name='text_align'] span").toHaveInnerHTML(
        `<i class="oi" aria-hidden="true" data-icon="format_align_center"> </i>`
    );
});

test.tags("desktop");
test("should focus the editable area after selecting a font size item", async () => {
    const { el } = await setupEditor("<p>[test]</p>");

    await expectElementCount(".o-we-toolbar", 1);
    const fontSizeInputEl = await getIframeInput(
        ".o-we-toolbar [name='font_size'] iframe.o_font_size_selector_iframe",
        "input[name='font_size_input']"
    );
    await contains(".o-we-toolbar [name='font_size']").click();
    expect(fontSizeInputEl).toBeFocused();
    await waitFor(".o_font_size_selector_menu .dropdown-item:contains('21')");
    await contains(".o_font_size_selector_menu .dropdown-item:contains('21')").click();
    expect(el).toBeFocused();
    expect(fontSizeInputEl).not.toBeFocused();
    expect(getContent(el)).toBe(`<p><span class="h2-fs">[test]</span></p>`);
});

test.tags("mobile");
test("should focus the editable area after selecting a font size item on mobile", async () => {
    const { el } = await setupEditor("<p>[test]</p>");

    await expectElementCount(".o-we-toolbar", 1);
    const fontSizeInputEl = await getIframeInput(
        ".o-we-toolbar [name='font_size'] iframe.o_font_size_selector_iframe",
        "input[name='font_size_input']"
    );
    await contains(fontSizeInputEl).click();
    await animationFrame();
    // In mobile the toolbar is hidden while o_bottom_sheet is opened.
    expect(el).toBeFocused();
    expect(fontSizeInputEl).not.toBeFocused();
    await waitFor(".o_font_size_selector_menu .dropdown-item:contains('21')");
    await contains(".o_font_size_selector_menu .dropdown-item:contains('21')").click();
    expect(el).toBeFocused();
    expect(fontSizeInputEl).not.toBeFocused();
    expect(getContent(el)).toBe(`<p><span class="h2-fs">[test]</span></p>`);
});

test.tags("desktop");
test("should not create empty extra nodes while changing format of link", async () => {
    const { el } = await setupEditor(
        `<p>[\ufeff<a href="http://test.com">\ufefftest.com\ufeff</a>\ufeff]</p>`
    );
    await expectElementCount(".o-we-toolbar", 1);
    const fontSizeInputEl = await getIframeInput(
        ".o-we-toolbar [name='font_size'] iframe.o_font_size_selector_iframe",
        "input[name='font_size_input']"
    );
    await contains(".o-we-toolbar [name='font_size']").click();
    expect(fontSizeInputEl).toBeFocused();
    await waitFor(".o_font_size_selector_menu .dropdown-item:contains('80')");
    await contains(".o_font_size_selector_menu .dropdown-item:contains('80')").click();
    expect(getContent(el)).toBe(
        `<p>[\ufeff<a href="http://test.com"><span class="display-1-fs">\ufefftest.com\ufeff</span></a>\ufeff]</p>`
    );
});

test.tags("mobile");
test("should not create empty extra nodes while changing format of link on mobile", async () => {
    const { el } = await setupEditor(
        `<p>[\ufeff<a href="http://test.com">\ufefftest.com\ufeff</a>\ufeff]</p>`
    );
    await expectElementCount(".o-we-toolbar", 1);
    const fontSizeInputEl = await getIframeInput(
        ".o-we-toolbar [name='font_size'] iframe.o_font_size_selector_iframe",
        "input[name='font_size_input']"
    );
    await contains(".o-we-toolbar [name='font_size']").click();
    // In mobile the toolbar is hidden while o_bottom_sheet is opened.
    await animationFrame();
    expect(fontSizeInputEl).not.toBeFocused();
    await waitFor(".o_font_size_selector_menu .dropdown-item:contains('80')");
    await contains(".o_font_size_selector_menu .dropdown-item:contains('80')").click();
    expect(getContent(el)).toBe(
        `<p>[\ufeff<a href="http://test.com"><span class="display-1-fs">\ufefftest.com\ufeff</span></a>\ufeff]</p>`
    );
});

test.tags("desktop");
test("toolbar works: display correct font size on select all", async () => {
    const { el } = await setupEditor("<p>test</p>");
    expect(getContent(el)).toBe("<p>test</p>");

    // set selection to open toolbar
    await expectElementCount(".o-we-toolbar", 0);
    setContent(el, "<p>[test]</p>");
    const style = getHtmlStyle(document);
    const getFontSizeFromVar = (cssVar) => {
        const strValue = getCSSVariableValue(cssVar, style);
        const remValue = parseFloat(strValue);
        const pxValue = convertNumericToUnit(remValue, "rem", "px", style);
        return Math.round(pxValue);
    };
    await waitFor(".o-we-toolbar");
    const fontSizeInputEl = await getIframeInput(
        ".o-we-toolbar [name='font_size'] iframe.o_font_size_selector_iframe",
        "input[name='font_size_input']"
    );
    await contains(".o-we-toolbar [name='font_size'].dropdown-toggle").click();
    await animationFrame();
    const h1Size = getFontSizeFromVar("h1-font-size");
    await contains(`.o_font_size_selector_menu .dropdown-item:contains('${h1Size}')`).click();
    expect(getContent(el)).toBe(`<p><span class="h1-fs">[test]</span></p>`);
    setContent(el, `<p><span class="h1-fs">te[]st</span></p>`);
    await waitForNone(".o-we-toolbar");
    await press(["ctrl", "a"]); // Select all
    await waitFor(".o-we-toolbar");
    expect(fontSizeInputEl).toHaveValue(h1Size);
});

test.tags("desktop");
test("toolbar works: displays correct font size on input", async () => {
    const { el } = await setupEditor("<p>test</p>");
    setContent(el, "<p>[test]</p>");
    await waitFor(".o-we-toolbar");

    const fontSizeInputEl = await getIframeInput(
        ".o-we-toolbar [name='font_size'] iframe.o_font_size_selector_iframe",
        "input[name='font_size_input']"
    );
    await contains(fontSizeInputEl).click();
    // Ensure that the input has the default font size value.
    expect(fontSizeInputEl).toHaveValue(14);
    expect(".o_font_size_selector_menu").toHaveCount(1);
    // Ensure that the selection is still present in the editable.
    expect(getContent(el)).toBe(`<p>[test]</p>`);
    expect(fontSizeInputEl).toBeFocused();

    fontSizeInputEl.value = 5;
    await manuallyDispatchProgrammaticEvent(fontSizeInputEl, "input", {
        inputType: "insertText",
    });
    await advanceTime(200);
    expect(fontSizeInputEl).toHaveValue(5);
    expectElementCount(".o_font_size_selector_menu", 1);
    fontSizeInputEl.blur();
    await animationFrame();
    // Responsive font-size: check for o_rfs class and clamp() value
    const rfsSpan = el.querySelector("span.o_rfs");
    expect(rfsSpan !== null).toBe(true);
    expect(rfsSpan.style.fontSize.startsWith("clamp(")).toBe(true);
    await expectElementCount(".o-we-toolbar", 1);
});

test.tags("desktop");
test("should allow font size up to 144px in editor", async () => {
    await setupEditor(`<p>[abc]</p>`);
    await waitFor(".o-we-toolbar");

    const fontSizeInputEl = await getIframeInput(
        ".o-we-toolbar [name='font_size'] iframe.o_font_size_selector_iframe",
        "input[name='font_size_input']"
    );
    await contains(fontSizeInputEl).click();
    // Ensure that the input has the default font size value.
    expect(fontSizeInputEl).toHaveValue(14);

    // Simulate entering a font size greater than 144px (backend limit)
    fontSizeInputEl.value = 200;
    await manuallyDispatchProgrammaticEvent(fontSizeInputEl, "input", {
        inputType: "insertText",
    });
    await advanceTime(200);
    // Displays correct input value entered by user
    expect(fontSizeInputEl).toHaveValue(200);

    fontSizeInputEl.blur();
    await animationFrame();
    // Value that clamped to the backend limit after blur
    expect(fontSizeInputEl).toHaveValue(144);
});

test.tags("mobile");
test("toolbar works: displays correct font size on input (mobile)", async () => {
    const { el } = await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");
    const iframeEl = queryOne(".o-we-toolbar [name='font_size'] iframe");
    expect(iframeEl).toHaveCount(1);
    const inputEl = iframeEl.contentWindow.document?.querySelector("input");
    expect(inputEl).toHaveValue(14);
    inputEl.select();
    await press("backspace");
    await press("backspace");
    await press("8");
    expect(inputEl).toHaveValue(8);
    await advanceTime(200);
    // Responsive font-size: check for o_rfs class and clamp() value
    const rfsSpan = el.querySelector("span.o_rfs");
    expect(rfsSpan !== null).toBe(true);
    expect(rfsSpan.style.fontSize.startsWith("clamp(")).toBe(true);
    await expectElementCount(".o-we-toolbar", 1);
});

test.tags("desktop");
test("toolbar works: font size dropdown closes on Enter and Escape key press", async () => {
    await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");

    const fontSizeInputEl = await getIframeInput(
        ".o-we-toolbar [name='font_size'] iframe.o_font_size_selector_iframe",
        "input[name='font_size_input']"
    );
    await contains(fontSizeInputEl).click();
    expect(".o_font_size_selector_menu").toHaveCount(1);

    await press("Enter");
    await animationFrame();
    expect(".o_font_size_selector_menu").toHaveCount(0);

    await contains(fontSizeInputEl).click();
    expect(".o_font_size_selector_menu").toHaveCount(1);
    await press("Escape");
    await animationFrame();
    expect(".o_font_size_selector_menu").toHaveCount(0);
});

test.tags("mobile");
test("toolbar works: font size dropdown closes on Escape key press (mobile)", async () => {
    await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");

    const iframeEl = queryOne(".o-we-toolbar [name='font_size'] iframe");
    expect(iframeEl).toHaveCount(1);
    const inputEl = iframeEl.contentWindow.document?.querySelector("input");
    await contains(inputEl).click();
    expect(".o_font_size_selector_menu").toHaveCount(1);

    await press("Escape");
    await waitForNone(".o_font_size_selector_menu", { timeout: 500 });
});

test.tags("desktop");
test("toolbar works: ArrowUp/Down and Tab moves focus to font size dropdown", async () => {
    await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");

    const fontSizeInputEl = await getIframeInput(
        ".o-we-toolbar [name='font_size'] iframe.o_font_size_selector_iframe",
        "input[name='font_size_input']"
    );
    await contains(fontSizeInputEl).click();
    expect(".o_font_size_selector_menu").toHaveCount(1);
    expect(fontSizeInputEl).toBeFocused();

    const fontSizeSelectorMenu = queryOne(".o_font_size_selector_menu div");
    await press("ArrowDown");
    await animationFrame();
    expect(".o_font_size_selector_menu").toHaveCount(1);
    expect(fontSizeSelectorMenu.firstElementChild).toBeFocused();

    await contains(fontSizeInputEl).click();
    expect(".o_font_size_selector_menu").toHaveCount(1);
    await press("ArrowUp");
    await animationFrame();
    expect(".o_font_size_selector_menu").toHaveCount(1);
    expect(fontSizeSelectorMenu.lastElementChild).toBeFocused();

    await contains(fontSizeInputEl).click();
    expect(".o_font_size_selector_menu").toHaveCount(1);
    await press("Tab");
    await animationFrame();
    expect(fontSizeSelectorMenu.firstElementChild).toBeFocused();
});

test.tags("mobile");
test("toolbar works: ArrowUp/Down moves focus to font size dropdown on mobile", async () => {
    await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");

    const fontSizeInputEl = await getIframeInput(
        ".o-we-toolbar [name='font_size'] iframe.o_font_size_selector_iframe",
        "input[name='font_size_input']"
    );
    await contains(fontSizeInputEl).click();
    expect(".o_font_size_selector_menu").toHaveCount(1);
    expect(fontSizeInputEl).toBeFocused();

    const fontSizeSelectorMenu = queryOne(".o_font_size_selector_menu div");
    await press("ArrowDown");
    await animationFrame();
    expect(".o_font_size_selector_menu").toHaveCount(1);
    expect(fontSizeSelectorMenu.firstElementChild).toBeFocused();

    await press("ArrowUp");
    await animationFrame();
    expect(".o_font_size_selector_menu").toHaveCount(1);
    expect(fontSizeSelectorMenu.lastElementChild).toBeFocused();
});

test.tags("desktop");
test("toolbar should not open on keypress tab inside table", async () => {
    const contentBefore = unformat(`
        <div class="o_table_wrapper"><table>
            <tbody>
                <tr>
                    <td><p>[]ab</p></td>
                    <td><p>cd</p></td>
                </tr>
            </tbody>
        </table></div>
    `);
    const contentAfter = unformat(`
        <p data-selection-placeholder=""><br></p>
        <div class="o_table_wrapper"><table>
            <tbody>
                <tr>
                    <td><p>ab</p></td>
                    <td><p>cd[]</p></td>
                </tr>
            </tbody>
        </table></div>
        <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
    `);

    const { el } = await setupEditor(contentBefore);
    await press("Tab");
    expect(getContent(el)).toBe(contentAfter);
    await animationFrame();
    await expectElementCount(".o-we-toolbar", 0);
});

test("toolbar open on single selected cell in table", async () => {
    const contentBefore = unformat(`
        <div class="o_table_wrapper"><table class="table table-bordered o_table">
            <tbody>
                <tr>
                    <td><p>[]<br></p></td>
                    <td><p><br></p></td>
                </tr>
                <tr>
                    <td><p><br></p></td>
                    <td><p><br></p></td>
                </tr>
            </tbody>
        </table></div>
    `);

    const { el } = await setupEditor(contentBefore);
    const targetTd = el.querySelector("td");
    const mouseDownPositionX = targetTd.getBoundingClientRect().left + 10;
    const mouseDownPositionY = targetTd.getBoundingClientRect().top + 10;
    const mouseMoveDiff = 40;
    manuallyDispatchProgrammaticEvent(targetTd, "mousedown", {
        detail: 1,
        clientX: mouseDownPositionX,
        clientY: mouseDownPositionY,
    });
    // Simulate mousemove horizontally for 40px.
    manuallyDispatchProgrammaticEvent(targetTd, "mousemove", {
        detail: 1,
        clientX: mouseDownPositionX + mouseMoveDiff,
        clientY: mouseDownPositionY,
    });
    manuallyDispatchProgrammaticEvent(targetTd, "mouseup", {
        detail: 1,
        clientX: mouseDownPositionX + mouseMoveDiff,
        clientY: mouseDownPositionY,
    });
    await animationFrame();
    await tick();
    expect(targetTd).toHaveClass("o_selected_td");
    await expectElementCount(".o-we-toolbar", 1);
});

test("toolbar opens when selecting table header cells", async () => {
    await setupEditor(`
        <table class="table table-bordered o_table">
            <tbody>
                <tr>
                    <th class="o_table_header">[Header 1</th>
                    <th class="o_table_header">Header 2]</th>
                </tr>
                <tr>
                    <td>Cell 1</td>
                    <td>Cell 2</td>
                </tr>
            </tbody>
        </table>
    `);
    await expectElementCount(".o-we-toolbar", 1);
});

test.tags("desktop");
test("Position toolbar correctly on table selection", async () => {
    const contentBefore = unformat(`
        <p>abcd</p>
        <p>abcd</p>
        <table class="table table-bordered o_table">
            <tbody>
                <tr>
                    <td><p><br></p></td>
                    <td><p>[<br></p></td>
                </tr>
                <tr>
                    <td><p><br></p></td>
                    <td><p>]<br></p></td>
                </tr>
            </tbody>
        </table>
    `);

    await setupEditor(contentBefore);
    await waitFor(".o-we-toolbar");
    const firstTd = queryFirst("td.o_selected_td");
    const toolbarOverlay = queryOne(".o-we-toolbar").parentElement;
    const toolbarRect = toolbarOverlay.getBoundingClientRect();
    const cellRect = firstTd.getBoundingClientRect();
    expect([toolbarRect.left, toolbarRect.bottom]).toMatch([cellRect.left, cellRect.top]);
});

test("should select table single cell when entire content is selected via mouse movement", async () => {
    const content = unformat(`
        <table class="table table-bordered o_table" style="width: 250px;">
            <tbody>
                <tr>
                    <td style="width: 200px;">
                        <p>abcdefghijklmno</p>
                        <p>abcdefghijklmnopqrs</p>
                        <p>abcdefg</p>
                    </td>
                    <td style="width: 50px;"><p><br></p></td>
                </tr>
                <tr>
                    <td><p><br></p></td>
                    <td><p><br></p></td>
                </tr>
            </tbody>
        </table>
    `);

    const { el } = await setupEditor(content);

    const firstTd = el.querySelector("td");
    const firstP = firstTd.firstChild;
    const lastP = firstTd.lastChild;

    // Simulate mousedown at the top of the first paragraph.
    const rectStart = firstP.getBoundingClientRect();
    manuallyDispatchProgrammaticEvent(firstP, "mousedown", {
        detail: 1,
        clientX: rectStart.left,
        clientY: rectStart.top,
    });

    // Set selection from start of first <p> to end of last <p>.
    setSelection({
        anchorNode: firstP.firstChild,
        anchorOffset: 0,
        focusNode: lastP.firstChild,
        focusOffset: nodeSize(lastP.firstChild),
    });
    await animationFrame();

    // Get bounding rect of selection range.
    const range = document.createRange();
    range.setStart(lastP.firstChild, 0);
    range.setEnd(lastP.firstChild, nodeSize(lastP.firstChild));
    const rect = range.getBoundingClientRect();

    // Simulate mousemove and mouseup events to complete the selection.
    manuallyDispatchProgrammaticEvent(lastP, "mousemove", {
        detail: 1,
        clientX: rect.right,
        clientY: rect.top,
    });
    manuallyDispatchProgrammaticEvent(lastP, "mousemove", {
        detail: 1,
        clientX: rect.right + 5,
        clientY: rect.top,
    });
    manuallyDispatchProgrammaticEvent(lastP, "mouseup", {
        detail: 1,
        clientX: rect.right + 5,
        clientY: rect.top,
    });

    await animationFrame();
    await tick();

    expect(firstTd).toHaveClass("o_selected_td");
    await expectElementCount(".o-we-toolbar", 1);
});

test("should select table single formatted cell when entire content is selected via mouse movement", async () => {
    const content = unformat(`
        <table class="table table-bordered o_table" style="width: 250px;">
            <tbody>
                <tr>
                    <td style="width: 200px;">
                        <p><strong>abcdefghijklmno</strong></p>
                        <p>
                            <font style="color: red;">
                                abcdefghijklmnopqrs
                            </font>
                        </p>
                        <p><em>abcdefg</em></p>
                    </td>
                    <td style="width: 50px;"><p><br></p></td>
                </tr>
                <tr>
                    <td><p><br></p></td>
                    <td><p><br></p></td>
                </tr>
            </tbody>
        </table>
    `);

    const { el } = await setupEditor(content);

    const firstTd = el.querySelector("td");
    const firstP = firstTd.firstElementChild;
    const lastP = firstTd.lastElementChild;

    const firstTextNode = firstP.querySelector("strong").firstChild;
    const lastTextNode = lastP.querySelector("em").firstChild;

    // Simulate mousedown at the top of the first paragraph.
    const rectStart = firstP.getBoundingClientRect();
    manuallyDispatchProgrammaticEvent(firstP, "mousedown", {
        clientX: rectStart.left,
        clientY: rectStart.top,
    });

    // Select from start of first formatted node to end of last formatted node.
    setSelection({
        anchorNode: firstTextNode,
        anchorOffset: 0,
        focusNode: lastTextNode,
        focusOffset: nodeSize(lastTextNode),
    });

    await animationFrame();

    // Simulate mouse movement until end of selection.
    const range = document.createRange();
    range.setStart(lastTextNode, 0);
    range.setEnd(lastTextNode, nodeSize(lastTextNode));
    const rect = range.getBoundingClientRect();

    manuallyDispatchProgrammaticEvent(lastP, "mousemove", {
        clientX: rect.right,
        clientY: rect.top,
    });

    manuallyDispatchProgrammaticEvent(lastP, "mousemove", {
        clientX: rect.right + 5,
        clientY: rect.top,
    });

    manuallyDispatchProgrammaticEvent(lastP, "mouseup", {
        clientX: rect.right + 5,
        clientY: rect.top,
    });

    await animationFrame();
    await tick();

    expect(firstTd).toHaveClass("o_selected_td");
    await expectElementCount(".o-we-toolbar", 1);
});

test.tags("desktop");
test("toolbar should close on keypress tab inside table", async () => {
    const contentBefore = unformat(`
        <div class="o_table_wrapper"><table>
            <tbody>
                <tr>
                    <td><p>[ab]</p></td>
                    <td><p>cd</p></td>
                </tr>
            </tbody>
        </table></div>
    `);
    const contentAfter = unformat(`
        <p data-selection-placeholder=""><br></p>
        <div class="o_table_wrapper"><table>
            <tbody>
                <tr>
                    <td><p>ab</p></td>
                    <td><p>cd[]</p></td>
                </tr>
            </tbody>
        </table></div>
        <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
    `);

    const { el } = await setupEditor(contentBefore);
    await waitFor(".o-we-toolbar");
    await press("Tab");
    expect(getContent(el)).toBe(contentAfter);
    await expectElementCount(".o-we-toolbar", 0);
});

test("toolbar works: show the correct vertical alignment", async () => {
    const { el } = await setupEditor(
        unformat(`
            <table class="table table-bordered o_table">
                <tbody>
                    <tr style="height: 100px;">
                        <td>[1</td>
                        <td></td>
                        <td>3</td>
                    </tr>
                    <tr style="height: 100px;">
                        <td>4</td>
                        <td>5]</td>
                        <td>6</td>
                    </tr>
                </tbody>
            </table>
        `)
    );
    await expandToolbar();
    expect("button[name='vertical_align'] svg[name='vertical_align_top']").toHaveCount(1);
    await click("button[name='vertical_align']");
    await animationFrame();
    await contains(".dropdown-menu button[name='vertical_align_middle']").click();
    expect("button[name='vertical_align'] svg[name='vertical_align_middle']").toHaveCount(1);
    expectElementCount(".dropdown-menu button.active svg[name='vertical_align_middle']", 0);
    expect(getContent(el)).toBe(
        unformat(`
            <p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr style="height: 100px;">
                        <td class="o_selected_td" style="vertical-align: middle;">[1</td>
                        <td class="o_selected_td" style="vertical-align: middle;"></td>
                        <td>3</td>
                    </tr>
                    <tr style="height: 100px;">
                        <td class="o_selected_td" style="vertical-align: middle;">4</td>
                        <td class="o_selected_td" style="vertical-align: middle;">5]</td>
                        <td>6</td>
                    </tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
        `)
    );
});

test("toolbar works: show the correct vertical alignment after undo/redo", async () => {
    const { el } = await setupEditor(
        unformat(`
            <table class="table table-bordered o_table">
                <tbody>
                    <tr style="height: 100px;">
                        <td>1</td>
                        <td>[</td>
                    </tr>
                    <tr style="height: 100px;">
                        <td>3</td>
                        <td>4]</td>
                    </tr>
                </tbody>
            </table>
        `)
    );
    await expandToolbar();
    expect("button[name='vertical_align'] svg[name='vertical_align_top']").toHaveCount(1);
    await click("button[name='vertical_align']");
    await animationFrame();
    await contains(".dropdown-menu button[name='vertical_align_bottom']").click();
    expect("button[name='vertical_align'] svg[name='vertical_align_bottom']").toHaveCount(1);
    expectElementCount(".dropdown-menu button.active svg[name='vertical_align_bottom']", 0);
    expect(getContent(el)).toBe(
        unformat(`
            <p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr style="height: 100px;">
                        <td>1</td>
                        <td class="o_selected_td" style="vertical-align: bottom;">[</td>
                    </tr>
                    <tr style="height: 100px;">
                        <td>3</td>
                        <td class="o_selected_td" style="vertical-align: bottom;">4]</td>
                    </tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
        `)
    );
    await press(["ctrl", "z"]);
    await animationFrame();
    expect("button[name='vertical_align'] svg[name='vertical_align_top']").toHaveCount(1);
    expect(getContent(el)).toBe(
        unformat(`
            <p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table">
                <tbody>
                    <tr style="height: 100px;">
                        <td>1</td>
                        <td>[</td>
                    </tr>
                    <tr style="height: 100px;">
                        <td>3</td>
                        <td>4]</td>
                    </tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
        `)
    );
    await press(["ctrl", "y"]);
    await animationFrame();
    expect("button[name='vertical_align'] svg[name='vertical_align_bottom']").toHaveCount(1);
    expect(getContent(el)).toBe(
        unformat(`
            <p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr style="height: 100px;">
                        <td>1</td>
                        <td class="o_selected_td" style="vertical-align: bottom;">[</td>
                    </tr>
                    <tr style="height: 100px;">
                        <td>3</td>
                        <td class="o_selected_td" style="vertical-align: bottom;">4]</td>
                    </tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
        `)
    );
});

test("toolbar buttons shouldn't be active without text node in the selection", async () => {
    await setupEditor("<div>[<p><br></p>]</div>");
    await waitFor(".o-we-toolbar");
    expect(".o-we-toolbar .btn.active").toHaveCount(0);
});

test("toolbar behave properly if selection has no range", async () => {
    const { el } = await setupEditor("<p>test</p>");

    await expectElementCount(".o-we-toolbar", 0);
    setContent(el, "<p>[test]</p>");
    await expectElementCount(".o-we-toolbar", 1);

    const selection = document.getSelection();
    selection.removeAllRanges();

    setContent(el, "<p>abc</p>");
    await expectElementCount(".o-we-toolbar", 0);
});

test("toolbar correctly show namespace button group and stop showing when namespace change", async () => {
    class TestPlugin extends Plugin {
        static id = "TestPlugin";
        resources = {
            properties: {
                predicate: (node) => closestElement(node, ".test_namespace"),
                toolbar: "aNamespace",
            },
            user_commands: { id: "test_cmd", run: () => null },
            toolbar_groups: withSequence(24, { id: "test_group", namespaces: ["aNamespace"] }),
            toolbar_items: [
                {
                    id: "test_btn",
                    groupId: "test_group",
                    commandId: "test_cmd",
                    description: "Test Button",
                    icon: "square",
                    iconClass: "oi-filled",
                },
            ],
        };
    }
    const { el } = await setupEditor(
        `<div class="test_namespace">[<section><p>abc</p></section><div>d]ef</div></div>`,
        { config: { includePlugins: [TestPlugin] } }
    );
    await expectElementCount(".o-we-toolbar .btn-group[data-group-id='test_group']", 1);
    setContent(el, "<div><section><p>[abc]</p></section><div>def</div></div>");
    await expectElementCount(".o-we-toolbar .btn-group[data-group-id='test_group']", 0);
});

test("toolbar does not evaluate isActive when namespace does not match", async () => {
    const { promise: isActivePromise, resolve: resolveIsActive } = Promise.withResolvers();
    class TestPlugin extends Plugin {
        static id = "TestPlugin";
        resources = {
            user_commands: { id: "test_cmd", run: () => null },
            toolbar_groups: withSequence(24, { id: "test_group", namespaces: ["image"] }),
            toolbar_items: [
                {
                    id: "test_btn",
                    groupId: "test_group",
                    commandId: "test_cmd",
                    description: "Test Button",
                    icon: "square",
                    iconClass: "oi-filled",
                    isActive: () => {
                        expect.step("image format evaluated");
                        resolveIsActive();
                    },
                },
            ],
        };
    }
    await setupEditor(
        `
        <div>
            <p>[Foo]</p>
            <img class="img-fluid" src="/web/static/img/logo.png">
        </div>
    `,
        {
            config: { includePlugins: [TestPlugin] },
        }
    );
    await waitFor(".o-we-toolbar");
    expect.verifySteps([]);
    await click("img");
    await isActivePromise;
    expect.verifySteps(["image format evaluated"]);
});

describe("compact toolbar", () => {
    test.tags("desktop");
    test("toolbar opens in 'compact' namespace by default", async () => {
        await setupEditor("<p>[test]</p>");
        await waitFor(".o-we-toolbar");
        expect(".o-we-toolbar").toHaveAttribute("data-namespace", "compact");
        await expandToolbar();
        expect(".o-we-toolbar").toHaveAttribute("data-namespace", "expanded");
    });

    test.tags("mobile");
    test("toolbar opens in 'expanded' namespace by default on mobile", async () => {
        await setupEditor("<p>[test]</p>");
        await waitFor(".o-we-toolbar");
        expect(".o-we-toolbar").toHaveAttribute("data-namespace", "expanded");
    });

    const patchToUseOnlyTestButtons = () =>
        patchWithCleanup(Editor.prototype, {
            getResource(resourceName) {
                const result = super.getResource(resourceName);
                if (resourceName === "toolbar_groups") {
                    return result.filter((group) =>
                        ["expand_toolbar", "test_group"].includes(group.id)
                    );
                }
                return result;
            },
        });
    let id = 0;
    const makeTestButton = (obj) => ({
        id: `btn_${id++}`,
        groupId: "test_group",
        commandId: "test_cmd",
        description: "Test Button",
        icon: "square",
        iconClass: "oi-filled",
        ...obj,
    });
    const repeat = (count, fn) => range(count).map(fn);

    test.tags("desktop");
    test("toolbar should not open in compact mode if expanded toolbar has less than 7 items", async () => {
        class TestPlugin extends Plugin {
            static id = "TestPlugin";
            resources = {
                user_commands: { id: "test_cmd", run: () => null },
                toolbar_groups: { id: "test_group" },
                toolbar_items: [
                    // 3 buttons in compact and expanded namespaces
                    ...repeat(3, () => makeTestButton({ namespaces: ["compact", "expanded"] })),
                    // 3 buttons in expanded only namespace
                    ...repeat(3, () => makeTestButton({ namespaces: ["expanded"] })),
                ],
            };
        }
        patchToUseOnlyTestButtons();
        await setupEditor("<p>[test]</p>", {
            config: { includePlugins: [TestPlugin] },
        });
        await waitFor(".o-we-toolbar");
        expect(".o-we-toolbar").toHaveAttribute("data-namespace", "expanded");
    });
    test.tags("desktop");
    test("toolbar should open in compact mode if expanded toolbar is big enough (>= 7 items)", async () => {
        class TestPlugin extends Plugin {
            static id = "TestPlugin";
            resources = {
                user_commands: { id: "test_cmd", run: () => null },
                toolbar_groups: { id: "test_group" },
                toolbar_items: [
                    // 3 buttons in compact and expanded namespaces
                    ...repeat(3, () => makeTestButton({ namespaces: ["compact", "expanded"] })),
                    // 4 buttons in expanded only namespace
                    ...repeat(4, () => makeTestButton({ namespaces: ["expanded"] })),
                ],
            };
        }
        patchToUseOnlyTestButtons();
        await setupEditor("<p>[test]</p>", {
            config: { includePlugins: [TestPlugin] },
        });
        await waitFor(".o-we-toolbar");
        expect(".o-we-toolbar").toHaveAttribute("data-namespace", "compact");
    });
    test.tags("desktop");
    test("toolbar should not open in compact mode if expanded toolbar has only one extra item", async () => {
        class TestPlugin extends Plugin {
            static id = "TestPlugin";
            resources = {
                user_commands: { id: "test_cmd", run: () => null },
                toolbar_groups: { id: "test_group" },
                toolbar_items: [
                    // 10 buttons in compact and expanded namespaces
                    ...repeat(10, () => makeTestButton({ namespaces: ["compact", "expanded"] })),
                    // 1 button in expanded only namespace
                    makeTestButton({ namespaces: ["expanded"] }),
                ],
            };
        }
        patchToUseOnlyTestButtons();
        await setupEditor("<p>[test]</p>", {
            config: { includePlugins: [TestPlugin] },
        });
        await waitFor(".o-we-toolbar");
        expect(".o-we-toolbar").toHaveAttribute("data-namespace", "expanded");
    });
    test.tags("desktop");
    test("toolbar should open in compact mode if expanded toolbar has more than one extra item", async () => {
        class TestPlugin extends Plugin {
            static id = "TestPlugin";
            resources = {
                user_commands: { id: "test_cmd", run: () => null },
                toolbar_groups: { id: "test_group" },
                toolbar_items: [
                    // 10 buttons in compact and expanded namespaces
                    ...repeat(10, () => makeTestButton({ namespaces: ["compact", "expanded"] })),
                    // 2 buttons in expanded only namespace
                    makeTestButton({ namespaces: ["expanded"] }),
                    makeTestButton({ namespaces: ["expanded"] }),
                ],
            };
        }
        patchToUseOnlyTestButtons();
        await setupEditor("<p>[test]</p>", {
            config: { includePlugins: [TestPlugin] },
        });
        await waitFor(".o-we-toolbar");
        expect(".o-we-toolbar").toHaveAttribute("data-namespace", "compact");
        await expandToolbar();
        expect(".o-we-toolbar").toHaveAttribute("data-namespace", "expanded");
    });
});

test.tags("desktop");
test("expanded toolbar reopens in 'compact' namespace by default after closing", async () => {
    const { el } = await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");
    expect(".o-we-toolbar").toHaveAttribute("data-namespace", "compact");
    await expandToolbar();
    expect(".o-we-toolbar").toHaveAttribute("data-namespace", "expanded");
    // Collapse selection
    setContent(el, "<p>test[]</p>");
    await waitForNone(".o-we-toolbar");
    // Reopen toolbar
    setContent(el, "<p>[test]</p>");
    await waitFor(".o-we-toolbar");
    expect(".o-we-toolbar").toHaveAttribute("data-namespace", "compact");
});

test.tags("desktop");
test("toolbar items without namespace default to 'expanded'", async () => {
    class TestPlugin extends Plugin {
        static id = "TestPlugin";
        resources = {
            user_commands: { id: "test_cmd", run: () => null },
            toolbar_groups: { id: "test_group" },
            toolbar_items: [
                {
                    id: "test_btn",
                    groupId: "test_group",
                    commandId: "test_cmd",
                    description: "Test Button",
                    icon: "square",
                },
            ],
        };
    }
    await setupEditor("<p>[test]</p>", {
        config: { includePlugins: [TestPlugin] },
    });
    await waitFor(".o-we-toolbar");
    // Test button in not present in compact toolbar
    expect(".o-we-toolbar .btn[name='test_btn']").toHaveCount(0);
    await expandToolbar();
    // Test button is present in expanded toolbar by default
    expect(".o-we-toolbar .btn[name='test_btn']").toHaveCount(1);
});

test.tags("desktop");
test("toolbar should open with image namespace the selection spans an image and whitespace", async () => {
    const { el } = await setupEditor(`<p>[abc]</p>`);
    // Make sure we start with a compact toolbar so we know that at the end when
    // we don't anymore it did in fact change and we're not just lagging behind
    // the DOM.
    await animationFrame();
    await expectElementCount(".o-we-toolbar", 1);
    expect(".o-we-toolbar").toHaveAttribute("data-namespace", "compact");
    expect(".o-we-toolbar .btn-group[data-group-id='font']").toHaveCount(1);
    expect(".o-we-toolbar .btn-group[data-group-id='decoration']").toHaveCount(1);
    setContent(
        el,
        `<p>[
            <img>
        ]</p>`
    );
    await waitFor(".o-we-toolbar[data-namespace='image']");
    expect(".o-we-toolbar").toHaveAttribute("data-namespace", "image");
    expect(".o-we-toolbar .btn-group[data-group-id='font']").toHaveCount(0);
    expect(".o-we-toolbar .btn-group[data-group-id='decoration']").toHaveCount(0);
});

test.tags("mobile");
test("toolbar should open with image namespace the selection spans an image and whitespace (mobile)", async () => {
    const { el } = await setupEditor(`<p>[abc]</p>`);
    // In mobile toolbar starts as expanded.
    await animationFrame();
    await expectElementCount(".o-we-toolbar", 1);
    expect(".o-we-toolbar").toHaveAttribute("data-namespace", "expanded");
    expect(".o-we-toolbar .btn-group[data-group-id='font']").toHaveCount(1);
    expect(".o-we-toolbar .btn-group[data-group-id='decoration']").toHaveCount(1);
    setContent(
        el,
        `<p>[
            <img>
        ]</p>`
    );
    await waitFor(".o-we-toolbar[data-namespace='image']");
    expect(".o-we-toolbar").toHaveAttribute("data-namespace", "image");
    expect(".o-we-toolbar .btn-group[data-group-id='font']").toHaveCount(0);
    expect(".o-we-toolbar .btn-group[data-group-id='decoration']").toHaveCount(0);
});

test.tags("desktop");
test("toolbar should not be visible for collapsed selection after image", async () => {
    await setupEditor(`<p><img class="img-fluid" src="/web/static/img/logo.png">[]</p>`);
    await animationFrame();
    await expectElementCount(".o-we-toolbar", 0);
});

test("plugins can create buttons with text in toolbar", async () => {
    class TestPlugin extends Plugin {
        static id = "TestPlugin";
        resources = {
            user_commands: { id: "test_cmd", run: () => null },
            toolbar_groups: withSequence(24, { id: "test_group" }),
            toolbar_items: [
                {
                    id: "test_btn",
                    groupId: "test_group",
                    commandId: "test_cmd",
                    description: "Test Button",
                    text: "Text button",
                },
            ],
        };
    }
    await setupEditor(`<div> <p class="foo">[Foo]</p> </div>`, {
        config: { includePlugins: [TestPlugin] },
    });
    await expandToolbar();
    expect("button[name='test_btn']").toHaveText("Text button");
});

test("toolbar buttons should have rounded corners at the edges of a group", async () => {
    await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");
    const buttonGroups = queryAll(".o-we-toolbar .btn-group");
    for (const group of buttonGroups) {
        for (let i = 0; i < group.children.length; i++) {
            const button = group.children[i];
            const computedStyle = getComputedStyle(button);
            const borderRadius = Object.fromEntries(
                ["top-left", "top-right", "bottom-left", "bottom-right"].map((corner) => [
                    corner,
                    Number.parseInt(computedStyle[`border-${corner}-radius`]),
                ])
            );
            // Should have rounded corners on the left only if first button
            if (i === 0) {
                expect(borderRadius["top-left"]).toBeGreaterThan(0);
                expect(borderRadius["bottom-left"]).toBeGreaterThan(0);
            } else {
                expect(borderRadius["top-left"]).toBe(0);
                expect(borderRadius["bottom-left"]).toBe(0);
            }
            // Should have rounded corners on the right only if last button
            if (i === group.children.length - 1) {
                expect(borderRadius["top-right"]).toBeGreaterThan(0);
                expect(borderRadius["bottom-right"]).toBeGreaterThan(0);
            } else {
                expect(borderRadius["top-right"]).toBe(0);
                expect(borderRadius["bottom-right"]).toBe(0);
            }
        }
    }
});

test("toolbar buttons should have title attribute", async () => {
    await setupEditor("<ul><li>[abc]</li></ul>");
    const toolbar = await waitFor(".o-we-toolbar");
    for (const button of toolbar.querySelectorAll("button")) {
        expect(button).toHaveAttribute("title");
    }
});

test("toolbar buttons should have title attribute with translated text", async () => {
    // Retrieve toolbar buttons descriptions in English
    const { editor, plugins } = await setupEditor("");
    // map function to get the title string value
    const itemDescriptionString = (item) =>
        item.description instanceof Function
            ? item.description().toString()
            : item.description.toString();

    // item.label could be a LazyTranslatedString so we ensure it is a string with toString()
    const descriptions = plugins.get("toolbar").getButtons().map(itemDescriptionString);
    editor.destroy();

    // Patch translations to return "Translated" for these terms
    patchTranslations({
        html_editor: Object.fromEntries(descriptions.map((title) => [title, "Translated"])),
    });

    // Instantiate a new editor.
    const { plugins: postPatchPlugins } = await setupEditor("<p>[abc]</p>");

    // Check that every registered button has the result of the call to _t
    postPatchPlugins
        .get("toolbar")
        .getButtons()
        .forEach((item) => {
            // item.label could be a LazyTranslatedString so we ensure it is a string with toString()
            expect(itemDescriptionString(item)).toBe("Translated");
        });

    await waitFor(".o-we-toolbar");

    // Check that every button has a title attribute with the translated description,
    // followed by its shortcut if it has one, or by its current value (e.g.
    // "Translated: Paragraph")
    for (const button of queryAll(".o-we-toolbar button")) {
        expect(button).toHaveAttribute("title", /^Translated( \(.+\)|: .+)?$/);
    }
});

test("toolbar button titles show the shortcut with the macOS key names", async () => {
    mockUserAgent("mac");
    await setupEditor("<p><strong>[test]</strong></p>");
    await expandToolbar();
    expect(".btn[name='bold']").toHaveAttribute("title", "Bold (⌘ + B)");
    expect(".btn[name='remove_format']").toHaveAttribute("title", "Remove Format");

    click(".btn[name='list_selector'].dropdown-toggle");
    await waitFor(".btn[name='bulleted_list']");
    expect(".btn[name='bulleted_list']").toHaveAttribute("title", "Bulleted list (⌘ + Shift + 8)");
});

test.tags("desktop");
test("keep the toolbar if the selection crosses two blocks, even if their contents aren't selected", async () => {
    const { el } = await setupEditor("<p>a</p><p>b</p>");
    await expectElementCount(".o-we-toolbar", 0);

    setContent(el, "<p>[a</p><p>]b</p>");
    await tick(); // selectionChange
    await animationFrame();
    await expectElementCount(".o-we-toolbar", 1);

    // This selection is possible when you double-click at the end of a line.
    setContent(el, "<p>a[</p><p>]b</p>");
    await tick(); // selectionChange
    await animationFrame();
    await expectElementCount(".o-we-toolbar", 0);
});

test.tags("desktop");
test("keep the toolbar if the selection crosses two blocks, even if their contents aren't selected (ignore whitespace)", async () => {
    const { el } = await setupEditor("<p>a</p>\n<p>b</p>");
    await expectElementCount(".o-we-toolbar", 0);

    setContent(el, "<p>[a</p>\n<p>]b</p>");
    await tick(); // selectionChange
    await animationFrame();
    await expectElementCount(".o-we-toolbar", 1);

    // This selection is possible when you double-click at the end of a line.
    setContent(el, "<p>a[</p>\n<p>]b</p>");
    await tick(); // selectionChange
    await animationFrame();
    await expectElementCount(".o-we-toolbar", 0);
});

test.tags("desktop");
test("toolbar should close on open link popover", async () => {
    await setupEditor("<p>[a]</p>");
    await expectElementCount(".o-we-toolbar", 1);
    await click(".o-we-toolbar [data-icon='link']");
    await expectElementCount(".o-we-toolbar", 0);
});

test.tags("desktop", "iframe");
test("toolbar should close on open link popover (iframe)", async () => {
    await setupEditor("<p>[a]</p>", { props: { iframe: true } });
    await expectElementCount(".o-we-toolbar", 1);
    await click(".o-we-toolbar [data-icon='link']");
    await expectElementCount(".o-we-toolbar", 0);
});

test.tags("desktop");
test("toolbar should close on edit link from preview", async () => {
    await setupEditor(`<p><a href="http://test.test/">[a]</a></p>`);
    await expectElementCount(".o-we-toolbar", 1);
    await click(".o-we-toolbar [data-icon='link']");
    await waitFor(".o-we-linkpopover");
    await click(".o_we_edit_link");
    await expectElementCount(".o-we-toolbar", 0);
});

test.tags("desktop");
test("close the toolbar if the selection contains any nodes (traverseNode = [], ignore zws)", async () => {
    const { el } = await setupEditor(`<p>ab<strong data-oe-zws-empty-inline=""></strong>cd</p>`);
    await expectElementCount(".o-we-toolbar", 0);

    setContent(el, `<p>a[b<strong data-oe-zws-empty-inline="">\u200B</strong>c]d</p>`);
    await tick(); // selectionChange
    await animationFrame();
    await expectElementCount(".o-we-toolbar", 1);

    setContent(el, `<p>ab<strong data-oe-zws-empty-inline="">[\u200B]</strong>cd</p>`);
    await tick(); // selectionChange
    await animationFrame();
    await expectElementCount(".o-we-toolbar", 0);
});

test.tags("desktop");
test("should not close image cropper while loading media", async () => {
    const base64Image =
        "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAgAAAAIAQMAAAD+wSzIAAAABlBMVEX///+/v7+jQ3Y5AAAADklEQVQI12P4AIX8EAgALgAD/aNpbtEAAAAASUVORK5CYII=";

    // This promise is needed to ensure that the `show` method has completed
    // before clicking on `Discard` button as it sets `isCropperActive` true
    // at the end. In `closeCropper` method `isCropperActive` must be true
    // to close the cropper.
    const cropperReadyPromise = new Promise((resolve) => {
        patchWithCleanup(ImageCrop.prototype, {
            async show(...args) {
                await super.show(...args);
                resolve();
            },
        });
    });
    // Mock backend image RPCs
    onRpc("/html_editor/get_image_info", async () => {
        await delay(50);
        return {
            original: { image_src: base64Image },
        };
    });

    // Setup editor with an image
    await setupEditor(`<p>[<img src="${base64Image}">]</p>`);
    await waitFor(".o-we-toolbar");

    await animationFrame();
    await click('.btn[name="image_crop"]');

    await waitFor('.btn:contains("Discard")', { timeout: 1000 });
    await click('.btn:contains("Discard")');
    await animationFrame();

    // Cropper should not close as the cropper still loading the image.
    expect('.btn:contains("Discard")').toHaveCount(1);

    // Once the image loaded we should be able to close
    await cropperReadyPromise;
    await click('.btn:contains("Discard")');
    await waitForNone('.btn:contains("Discard")', { timeout: 1500 });
});

test("toolbar shouldn't be visible if namespace === disabled", async () => {
    const { el } = await setupEditor("<p>[test]<img></p>", {
        config: {
            resources: {
                properties: withSequence(1, { predicate: "IMG", toolbar: DISABLED_NAMESPACE }),
            },
        },
    });

    await expectElementCount(".o-we-toolbar", 1);
    setContent(el, "<p>test[<img>]</p>");
    await animationFrame();
    await expectElementCount(".o-we-toolbar", 0);
});

test.tags("desktop", "iframe");
test("toolbar should close when clicked outside the iframe", async () => {
    await setupEditor("<p>[a]</p>", { props: { iframe: true } });
    await expectElementCount(".o-we-toolbar", 1);
    // click outside the iframe
    await click(".o-main-components-container");
    await expectElementCount(".o-we-toolbar", 0);
});

test.tags("desktop", "iframe");
test("toolbar should close when clicked outside the iframe (even if selection got in the toolbar)", async () => {
    await setupEditor("<p>[a]</p>", { props: { iframe: true } });
    await expectElementCount(".o-we-toolbar", 1);
    const sepEl = queryFirst(".o-we-toolbar .o-we-toolbar-vertical-separator");
    setSelection({ anchorNode: sepEl, anchorOffset: 0 });
    await expectElementCount(".o-we-toolbar", 1);
    // click outside the iframe
    await click(".o-main-components-container");
    await expectElementCount(".o-we-toolbar", 0);
});

describe.tags("desktop");
describe("toolbar open and close on user interaction", () => {
    describe("mouse", () => {
        test("toolbar should not open while mousedown (only after mouseup)", async () => {
            const { el } = await setupEditor("<p>test</p>");
            await expectElementCount(".o-we-toolbar", 0);

            await pointerDown(el);
            // <p>[]test</p>
            setSelection({ anchorNode: el.children[0], anchorOffset: 0 });
            await tick(); // selectionChange
            // Simulate extending the selection with mousedown
            // <p>[test]</p>
            setSelection({ anchorNode: el.children[0], anchorOffset: 0, focusOffset: 1 });
            await tick(); // selectionChange

            await animationFrame();
            await expectElementCount(".o-we-toolbar", 0);

            await pointerUp(el);
            await expectElementCount(".o-we-toolbar", 1);
        });

        test("toolbar should open on mouseup after selecting text (even if mouseup happens outside the editable)", async () => {
            const { el } = await setupEditor("<p>test</p>");
            await expectElementCount(".o-we-toolbar", 0);

            await pointerDown(el);
            // <p>[]test</p>
            setSelection({ anchorNode: el.children[0], anchorOffset: 0 });
            await tick(); // selectionChange
            // Simulate extending the selection with mousedown
            // <p>[test]</p>
            setSelection({ anchorNode: el.children[0], anchorOffset: 0, focusOffset: 1 });
            await tick(); // selectionChange

            await animationFrame();
            await expectElementCount(".o-we-toolbar", 0);

            await pointerUp(el.ownerDocument);
            await expectElementCount(".o-we-toolbar", 1);
        });

        test("deferred toolbar update after destroy does not crash", async () => {
            const { el, editor, plugins } = await setupEditor("<p>[test]</p>", {
                props: { iframe: true },
            });
            await waitFor(".o-we-toolbar");
            const toolbarPlugin = plugins.get("toolbar");
            const iframeDoc = el.ownerDocument;

            // Capture the selection data while the editor is still alive: this is
            // what a pending (debounced) toolbar update carries with it.
            const selectionData = editor.shared.selection.getSelectionData();

            // Tear down the editor the way its view does: `willBeRemoved` keeps
            // the editable's contenteditable attribute (so the update still passes
            // its editability checks)...
            editor.destroy(true);
            expect(toolbarPlugin.isDestroyed).toBe(true);
            // ...then the iframe is removed from the DOM, nulling out defaultView.
            iframeDoc.defaultView.frameElement.remove();
            expect(iframeDoc.defaultView).toBe(null);

            // Simulate the surviving deferred update. Without the `isDestroyed`
            // guard in `_updateToolbar`, this crashes in `getFilteredTargetedNodes`
            // with: TypeError: Cannot read properties of null (reading
            // 'getComputedStyle').
            toolbarPlugin.updateToolbar(selectionData);
            await advanceTime(DELAY_TOOLBAR_OPEN);

            expect(toolbarPlugin.getIsToolbarOpen()).toBe(false);
        });

        test("toolbar should close on mousedown", async () => {
            const { el } = await setupEditor("<p>[test]</p><p>text</p>");
            await waitFor(".o-we-toolbar");

            await pointerDown(el);
            // <p>test</p><p>[]text</p>
            setSelection({ anchorNode: el.children[1], anchorOffset: 0 });
            await tick(); // selectionChange
            await expectElementCount(".o-we-toolbar", 0);

            await pointerUp(el);
            await tick();
            expect(getContent(el)).toBe("<p>test</p><p>[]text</p>");
            await animationFrame();
            await expectElementCount(".o-we-toolbar", 0);
        });

        test("toolbar should close on mousedown (2)", async () => {
            const { el } = await setupEditor("<p>[test]</p>");

            /** @todo fix warnings */
            patchWithCleanup(console, { warn: () => {} });

            await waitFor(".o-we-toolbar");

            // Mousedown on the selected text: it does not change the selection until mouseup
            await pointerDown(el);
            await tick();
            await expectElementCount(".o-we-toolbar", 0);

            await pointerUp(el);
            setContent(el, "<p>[]test</p>");
            await tick();
            await animationFrame();
            await expectElementCount(".o-we-toolbar", 0);
        });

        test("toolbar should open on double click", async () => {
            const { el } = await setupEditor("<p>test</p>");
            const p = el.firstElementChild;

            await simulateDoubleClickSelect(p);
            expect(getContent(el)).toBe("<p>[test]</p>");
            // toolbar open after double click is debounced
            await advanceTime(DELAY_TOOLBAR_OPEN);
            await animationFrame();
            await expectElementCount(".o-we-toolbar", 1);
        });

        test("toolbar should open on triple click", async () => {
            const { el } = await setupEditor("<p>test text</p>");
            const p = el.firstElementChild;

            await simulateTripleClickSelect(p);
            expect(getContent(el)).toBe("<p>[test text]</p>");
            // toolbar open after triple click is debounced
            await advanceTime(DELAY_TOOLBAR_OPEN);
            await expectElementCount(".o-we-toolbar", 1);
        });

        test("toolbar should not open between double and triple click", async () => {
            // Track toolbar updates to assert debouncing behavior.
            patchWithCleanup(ToolbarPlugin.prototype, {
                triggerDebouncedUpdateToolbar(...args) {
                    expect.step("triggerDebouncedUpdateToolbar");
                    return super.triggerDebouncedUpdateToolbar(...args);
                },
                _updateToolbar(...args) {
                    expect.step("updateToolbar");
                    return super._updateToolbar(...args);
                },
            });
            const { el } = await setupEditor("<p>test text[]</p>");
            const p = el.firstElementChild;

            // setupEditor with a selection marker triggers an initial updateToolbar
            // via selectionchange_handlers. Clear these setup steps before the test.
            // Since _updateToolbar is called asynchronously by the debounce(..., 0)
            // wrapper, wait for it to complete.
            await tick();
            expect.verifySteps(["updateToolbar"]);

            // Double click: first click is synchronous, second schedules debounced update
            await firstClick(p);
            // Freeze time so the clock only moves with advanceTime, not with real time.
            // Done after the first click, which waits for its update on the real clock.
            freezeTime();
            await secondClick(p);
            expect(getContent(el)).toBe("<p>[test] text</p>");
            expect.verifySteps(["updateToolbar", "triggerDebouncedUpdateToolbar"]);

            // Debounced update is not executed yet
            await advanceTime(100);
            expect.verifySteps([]);

            // Third click: cancels scheduled update and schedules a new one
            await thirdClick(p);
            expect(getContent(el)).toBe("<p>[test text]</p>");
            expect.verifySteps(["triggerDebouncedUpdateToolbar"]);

            // Scheduled update is executed after the full debounce delay
            await advanceTime(DELAY_TOOLBAR_OPEN);
            expect.verifySteps(["updateToolbar"]);
        });

        test("toolbar should not open after triple click while mouse is down", async () => {
            const { el } = await setupEditor("<p>test text</p>");
            const p = el.firstElementChild;

            await simulateDoubleClickSelect(p);
            await pointerDown(p);
            manuallyDispatchProgrammaticEvent(p, "mousedown", { detail: 3 });
            setSelection({ anchorNode: p, anchorOffset: 0, focusOffset: 1 });
            await tick(); // selectionChange
            expect(getContent(el)).toBe("<p>[test text]</p>");
            await advanceTime(DELAY_TOOLBAR_OPEN);
            // Toolbar is not open yet, waiting for mouseup
            await expectElementCount(".o-we-toolbar", 0);

            // Mouse up
            manuallyDispatchProgrammaticEvent(p, "mouseup", { detail: 3 });
            manuallyDispatchProgrammaticEvent(p, "click", { detail: 3 });
            await advanceTime(DELAY_TOOLBAR_OPEN);
            await expectElementCount(".o-we-toolbar", 1);
        });

        test("toolbar should not move on click toolbar button", async () => {
            const { el } = await setupEditor(
                `<p style="padding-top: 100px">aaaaaaaaaaaaa [test] bbbbbbbbbbbbb</p>`
            );
            await animationFrame();
            await expectElementCount(".o-we-toolbar", 1);

            const overlay = queryOne(".o-we-toolbar").parentElement;
            const top = parseFloat(overlay.style.top);
            const left = parseFloat(overlay.style.left);

            await contains(".o-we-toolbar button[name='bold']").click();
            expect(getContent(el)).toBe(
                `<p style="padding-top: 100px">aaaaaaaaaaaaa <strong>[test]</strong> bbbbbbbbbbbbb</p>`
            );
            expect(parseFloat(overlay.style.top)).toBeCloseTo(top);
            expect(parseFloat(overlay.style.left)).toBeCloseTo(left);
            expect(overlay.style.visibility).toBe("visible");
        });
    });

    describe("keyboard", () => {
        test("toolbar should not open on keydown Arrow (only after keyup)", async () => {
            const { el } = await setupEditor("<p>[]test</p>");
            await expectElementCount(".o-we-toolbar", 0);

            await keyDown(["Shift", "ArrowRight"]);
            setContent(el, "<p>[t]est</p>");
            await tick(); // selectionChange

            await animationFrame();
            await expectElementCount(".o-we-toolbar", 0);

            await keyUp(["Shift", "ArrowRight"]);

            await advanceTime(DELAY_TOOLBAR_OPEN); // Toolbar open on keyup is debounced
            await expectElementCount(".o-we-toolbar", 1);
        });

        test("toolbar should close on keydown Arrow", async () => {
            const { el } = await setupEditor("<p>[tes]t</p>");
            await waitFor(".o-we-toolbar");

            // Toolbar should close on keydown
            await keyDown(["Shift", "ArrowRight"]);
            setContent(el, "<p>[test]</p>");
            await tick(); // selectionChange
            await waitForNone(".o-we-toolbar");
            await expectElementCount(".o-we-toolbar", 0);

            // Toolbar should open after keyup
            await keyUp(["Shift", "ArrowRight"]);

            await advanceTime(DELAY_TOOLBAR_OPEN); // toolbar open on keyup is debounced
            await expectElementCount(".o-we-toolbar", 1);
        });

        test("toolbar should not close on keydown shift or control", async () => {
            await setupEditor("<p>[tes]t</p>");
            await waitFor(".o-we-toolbar");

            // Toolbar should not close on keydown shift
            await keyDown(["Shift"]);
            await tick();
            await expectElementCount(".o-we-toolbar", 1);

            await keyUp(["Shift"]);
            await tick();
            await expectElementCount(".o-we-toolbar", 1);

            // Toolbar should not close on keydown ctrl
            await keyDown(["Control"]);
            await tick();
            await expectElementCount(".o-we-toolbar", 1);

            await keyUp(["Control"]);
            await tick();
            await expectElementCount(".o-we-toolbar", 1);
        });

        test("toolbar should not open between keystrokes separated by a short interval", async () => {
            const { el } = await setupEditor("<p>[]test</p>");
            await expectElementCount(".o-we-toolbar", 0);

            // Keystroke # 1
            await keyDown(["Shift", "ArrowRight"]);
            setContent(el, "<p>[t]est</p>");
            await tick(); // selectionChange
            await keyUp(["Shift", "ArrowRight"]);
            await advanceTime(100);
            expect(".o-we-toolbar").toHaveCount(0);

            // Keystroke # 2
            await keyDown(["Shift", "ArrowRight"]);
            setContent(el, "<p>[te]st</p>");
            await tick(); // selectionChange
            await keyUp(["Shift", "ArrowRight"]);
            await advanceTime(100);
            expect(".o-we-toolbar").toHaveCount(0);

            // Toolbar opens some time after the last keyup
            await advanceTime(DELAY_TOOLBAR_OPEN);
            await expectElementCount(".o-we-toolbar", 1);
        });

        test("toolbar should open on Cmd+Shift+Arrow on macOS", async () => {
            mockUserAgent("mac");
            const { el } = await setupEditor("<p>[]test</p>");
            await expectElementCount(".o-we-toolbar", 0);

            // Simulate Cmd+Shift+ArrowRight: keydown fires but keyup is suppressed by macOS
            await keyDown(["Meta", "Shift", "ArrowRight"]);
            setContent(el, "<p>[test]</p>");
            await tick(); // selectionChange

            await animationFrame();
            // Toolbar should still be closed
            await expectElementCount(".o-we-toolbar", 0);

            // keyup is NOT fired (macOS suppresses it when Cmd is held)
            // selectionchange fires and acts as the fallback trigger
            manuallyDispatchProgrammaticEvent(document, "selectionchange");
            await tick();

            // wait for the debounced toolbar update
            await advanceTime(500);
            await expectElementCount(".o-we-toolbar", 1);
        });

        test("toolbar should not open with a collapsed selection inside a contenteditable=false", async () => {
            await setupEditor(`<div contenteditable="false"><p>[]test</p></div>`);
            await animationFrame();
            await expectElementCount(".o-we-toolbar", 0);
        });

        test("toolbar should not open with a non-collapsed selection inside a contenteditable=false", async () => {
            await setupEditor(`<div contenteditable="false"><p>[test]</p></div>`);
            await animationFrame();
            await expectElementCount(".o-we-toolbar", 0);
        });
    });
});

describe.tags("mobile");
describe("history", () => {
    test("toolbar should have history buttons on mobile", async () => {
        const { el, editor } = await setupEditor("<p>test</p>");
        setContent(el, "<p>test[]</p>");
        await expectElementCount(".o-we-toolbar", 1);

        // Check that the history buttons are present and disabled
        expect(".btn[name='undo']").toHaveClass("disabled");
        expect(".btn[name='redo']").toHaveClass("disabled");

        // Make changes
        await insertText(editor, "X");
        expect(getContent(el)).toBe("<p>testX[]</p>");

        // Undo becomes available
        await waitFor(".btn[name='undo']:not(.disabled)");
        expect(".btn[name='undo']").not.toHaveClass("disabled");
        expect(".btn[name='redo']").toHaveClass("disabled");

        // Click on undo
        click(".btn[name='undo']");
        await animationFrame();
        expect(getContent(el)).toBe("<p>test[]</p>");

        // Redo becomes available, and undo disabled
        await waitFor(".btn[name='redo']:not(.disabled)");
        expect(".btn[name='undo']").toHaveClass("disabled");
        expect(".btn[name='redo']").not.toHaveClass("disabled");

        // Click on redo
        click(".btn[name='redo']");
        await animationFrame();
        expect(getContent(el)).toBe("<p>testX[]</p>");

        // Same state as before (can undo, cannot redo)
        await waitFor(".btn[name='undo']:not(.disabled)");
        expect(".btn[name='undo']").not.toHaveClass("disabled");
        expect(".btn[name='redo']").toHaveClass("disabled");
    });
});

describe.tags("mobile");
describe("indentation", () => {
    test("toolbar should have indentation buttons on mobile", async () => {
        const { el } = await setupEditor("<p>[]ab</p>");
        await expectElementCount(".o-we-toolbar", 1);
        await expandToolbar();
        expect(".btn-group[data-group-id='indentationMobile']").toHaveCount(1);

        const buttonGroups = queryAllAttributes(".o-we-toolbar .btn-group", "data-group-id");
        expect(buttonGroups.indexOf("indentationMobile")).toBe(buttonGroups.indexOf("layout") + 1);
        expect(".btn[name='indent'] .oi[data-icon='format_indent_increase']").toHaveCount(1);
        expect(".btn[name='outdent'] .oi[data-icon='format_indent_decrease']").toHaveCount(1);

        await click(".btn[name='indent']");
        expect(getContent(el)).toBe(`<p>${oeTab(TAB_WIDTH, false)}[]ab</p>`);
        await click(".btn[name='outdent']");
        expect(getContent(el)).toBe(`<p>[]ab</p>`);
    });

    test("indent button should indent the whole paragraph when the cursor is in the middle", async () => {
        const { el } = await setupEditor("<p>a[]b</p>");
        await expectElementCount(".o-we-toolbar", 1);
        await expandToolbar();

        await click(".btn[name='indent']");
        expect(getContent(el)).toBe(`<p>${oeTab(TAB_WIDTH, false)}a[]b</p>`);
        await click(".btn[name='outdent']");
        expect(getContent(el)).toBe(`<p>a[]b</p>`);
    });

    test("indentation buttons should indent and outdent a list item on mobile", async () => {
        const { el } = await setupEditor(
            unformat(`
                <ul>
                    <li>a</li>
                    <li>[]b</li>
                </ul>`)
        );
        await expectElementCount(".o-we-toolbar", 1);
        await expandToolbar();

        await click(".btn[name='indent']");
        expect(getContent(el)).toBe(
            unformat(`
                <ul>
                    <li>
                        <p>a</p>
                        <ul>
                            <li>[]b</li>
                        </ul>
                    </li>
                </ul>`)
        );

        await click(".btn[name='outdent']");
        expect(getContent(el)).toBe(
            unformat(`
                <ul>
                    <li><p>a</p></li>
                    <li>[]b</li>
                </ul>`)
        );
    });

    test("indentation buttons should not be available in a table cell on mobile", async () => {
        await setupEditor(
            unformat(`
                <table>
                    <tbody>
                        <tr>
                            <td><p>[]ab</p></td><td><p>cd</p></td>
                        </tr>
                    </tbody>
                </table>`)
        );
        await expectElementCount(".o-we-toolbar", 1);
        await expandToolbar();
        expect(".btn[name='indent']").toHaveCount(0);
        expect(".btn[name='outdent']").toHaveCount(0);
    });

    test("indentation buttons should be available in a list item in a table cell on mobile", async () => {
        await setupEditor(
            unformat(`
                <table>
                    <tbody>
                        <tr>
                            <td><ul><li>a</li><li>[]b</li></ul></td>
                        </tr>
                    </tbody>
                </table>`)
        );
        await expectElementCount(".o-we-toolbar", 1);
        await expandToolbar();
        expect(".btn[name='indent'] .oi[data-icon='format_indent_increase']").toHaveCount(1);
        expect(".btn[name='outdent'] .oi[data-icon='format_indent_decrease']").toHaveCount(1);
    });

    test("indentation buttons should not be available in a cell of a table inside a list on mobile", async () => {
        await setupEditor(
            unformat(`
                <ul>
                    <li>
                        <p>a</p>
                        <table>
                            <tbody>
                                <tr>
                                    <td><p>[]b</p></td>
                                </tr>
                            </tbody>
                        </table>
                    </li>
                </ul>`)
        );
        await expectElementCount(".o-we-toolbar", 1);
        await expandToolbar();
        expect(".btn[name='indent']").toHaveCount(0);
        expect(".btn[name='outdent']").toHaveCount(0);
    });
});

test("toolbar update should be run only once", async () => {
    let counter = 0;
    patchWithCleanup(ToolbarPlugin.prototype, {
        _updateToolbar(...args) {
            super._updateToolbar(...args);
            counter++;
        },
    });
    const { el } = await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");
    counter = 0;
    click(".o-we-toolbar .btn[name='bold'][aria-pressed='false']");
    await waitFor(".btn[name='bold'][aria-pressed='true'].active");
    expect(getContent(el)).toBe("<p><strong>[test]</strong></p>");
    expect(counter).toBe(1);
});

test("toolbar strikethrough buttons should not be active when checked list is strikethrough using o_checked class", async () => {
    const { el } = await setupEditor(
        '<ul class="o_checklist"><li class="o_checked">[test]</li></ul>'
    );
    await expandToolbar();
    expect(".o-we-toolbar .btn[name='strikethrough'][aria-pressed='false']").toHaveCount(1);
    expect(".o-we-toolbar .btn[name='strikethrough']").not.toHaveClass("active");
    await contains(".o-we-toolbar .btn[name='strikethrough']").click();
    await waitFor(".btn[name='strikethrough'][aria-pressed='true'].active");
    expect(getContent(el)).toBe(
        '<ul class="o_checklist"><li class="o_checked"><s>[test]</s></li></ul>'
    );
    expect(".o-we-toolbar .btn[name='strikethrough']").toHaveClass("active");
    await contains(".o-we-toolbar .btn[name='strikethrough']").click();
    await waitFor(".btn[name='strikethrough'][aria-pressed='false']:not(.active)");
    expect(getContent(el)).toBe('<ul class="o_checklist"><li class="o_checked">[test]</li></ul>');
    expect(".o-we-toolbar .btn[name='strikethrough']").not.toHaveClass("active");
});

test.tags("desktop");
test("dropdown menu should not overflow scroll container", async () => {
    class Test extends models.Model {
        name = fields.Char();
        txt = fields.Html();
        _records = [{ id: 1, name: "Test", txt: "<p>text</p>".repeat(50) }];
    }

    defineModels([Test]);
    await mountView({
        type: "form",
        resId: 1,
        resModel: "test",
        arch: `
            <form>
                <field name="name"/>
                <field name="txt" widget="html"/>
            </form>`,
    });

    const top = (rangeOrElement) => rangeOrElement.getBoundingClientRect().top;
    const bottom = (elementOrRange) => elementOrRange.getBoundingClientRect().bottom;
    const scrollableElement = queryOne(".o_content");
    const editable = queryOne(".odoo-editor-editable");

    // Select a paragraph in the middle of the text
    const fifthParagraph = editable.children[5];
    setSelection({
        anchorNode: fifthParagraph,
        anchorOffset: 0,
        focusNode: fifthParagraph,
        focusOffset: 1,
    });
    const range = document.getSelection().getRangeAt(0);

    await expandToolbar();
    const toolbar = queryOne(".o-we-toolbar");

    // Toolbar should be above the selection
    expect(bottom(toolbar)).toBeLessThan(top(range));

    // Color selector
    await contains(".o-we-toolbar .o-select-color-foreground").click();
    await expectElementCount(".o_font_color_selector", 1);
    const colorSelector = queryOne(".o_font_color_selector");

    // Scroll down to bring the toolbar close to the top
    let scrollStep = top(toolbar) - top(scrollableElement);
    scrollableElement.scrollTop += scrollStep;
    await animationFrame();

    // Toolbar should be below the selection
    expect(top(toolbar)).toBeGreaterThan(bottom(range));

    // Scroll down to make the toolbar overflow the scroll container
    scrollStep = top(toolbar);
    scrollableElement.scrollTop += scrollStep;
    await animationFrame();
    await advanceTime(200);

    // Toolbar should be invisible
    expect(toolbar).not.toBeVisible();

    // Color selector should be invisible
    expect(colorSelector).not.toBeVisible();

    // Scroll up to make toolbar visible
    scrollableElement.scrollTop = 0;
    await animationFrame();
    await advanceTime(200);
    expect(toolbar).toBeVisible();

    // Color selector should be visible along with toolbar
    expect(colorSelector).toBeVisible();

    // Font selector
    await contains(".o-we-toolbar [name='font_type'].dropdown-toggle").click();
    await expectElementCount(".o_font_type_selector_menu", 1);
    const fontTypeSelector = queryOne(".o_font_type_selector_menu");

    // Scroll down to make the toolbar overflow the scroll container
    scrollStep = top(toolbar);
    scrollableElement.scrollTop += scrollStep;
    await animationFrame();

    // Toolbar should be invisible
    expect(toolbar).not.toBeVisible();

    // Font selector should be invisible
    expect(fontTypeSelector).not.toBeVisible();

    // Scroll up to make toolbar visible
    scrollableElement.scrollTop -= scrollStep;
    await animationFrame();
    expect(toolbar).toBeVisible();

    // Font selector should be visible
    expect(fontTypeSelector).toBeVisible();
});

test.tags("desktop");
test("toolbar should not be displayed when only invisible nodes are selected", async () => {
    const { el } = await setupEditor(
        `<div><p>[abc]</p><h1 class="d-none">I'm not displayed</h1></div>`
    );
    await waitFor(".o-we-toolbar");
    await expectElementCount(".o-we-toolbar", 1);
    setContent(el, `<div><p>abc</p><h1 class="d-none">[I'm not displayed]</h1></div>`);
    await expectElementCount(".o-we-toolbar", 0);
});

test("should highlight text color button on color picker opened", async () => {
    await setupEditor(`<div><p>[abc]</p></div>`);
    await waitFor(".o-we-toolbar");
    await expandToolbar();
    expect(".o-select-color-foreground[aria-expanded='false']").not.toHaveClass("active");
    await click(".o-select-color-foreground");
    await waitFor(".o_font_color_selector");
    expect(".o-select-color-foreground[aria-expanded='true']").toHaveClass("active");
});

test("formats should be enabled when inline code selected", async () => {
    await setupEditor(`<div class="o-paragraph">[ab<code class="o_inline_code">code</code>]</div>`);
    await expectElementCount(".o-we-toolbar", 1);
    await click(`[name="bold"]`);
    await waitFor(`[name="bold"][aria-pressed="true"].active`);

    expect("strong").toHaveCount(1);

    await click(`[name="bold"].active`);
    await waitFor(`[name="bold"][aria-pressed="false"]:not(.active)`);

    expect("strong").toHaveCount(0);
});

test("font size class should be preserved when replacing HTML element text", async () => {
    const { el, editor } = await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");

    await click(".o-we-toolbar [name='font_size']");
    await waitFor(".o_font_size_selector_menu .dropdown-item:contains('21')");

    await click(".o_font_size_selector_menu .dropdown-item:contains('21')");
    await animationFrame();
    expect(el).toBeFocused();
    expect(getContent(el)).toBe(`<p><span class="h2-fs">[test]</span></p>`);

    await insertText(editor, "a");
    await animationFrame();
    expect(getContent(el)).toBe(`<p><span class="h2-fs">a[]</span></p>`);
});

test.tags("desktop");
test("font-size should be preserved when replacing HTML element text (desktop)", async () => {
    const { el, editor } = await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");

    const fontSizeInputEl = await getIframeInput(
        ".o-we-toolbar [name='font_size'] iframe.o_font_size_selector_iframe",
        "input[name='font_size_input']"
    );
    await click(fontSizeInputEl);

    fontSizeInputEl.value = 21;
    await manuallyDispatchProgrammaticEvent(fontSizeInputEl, "input", {
        inputType: "insertText",
    });
    // Trigger the 200ms debounce on the font size input
    await advanceTime(200);
    await press("Enter");
    await animationFrame();

    expect(el).toBeFocused();
    expect(getContent(el)).toBe(`<p><span style="font-size: 21px;">[test]</span></p>`);

    await insertText(editor, "a");
    await animationFrame();
    expect(getContent(el)).toBe(`<p><span style="font-size: 21px;">a[]</span></p>`);
});

test.tags("mobile");
test("font-size should be preserved when replacing HTML element text", async () => {
    const { el, editor } = await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");

    const fontSizeInputEl = await getIframeInput(
        ".o-we-toolbar [name='font_size'] iframe.o_font_size_selector_iframe",
        "input[name='font_size_input']"
    );
    await click(fontSizeInputEl);

    fontSizeInputEl.value = 21;
    await manuallyDispatchProgrammaticEvent(fontSizeInputEl, "input", {
        inputType: "insertText",
    });
    // Trigger the 200ms debounce on the font size input
    await advanceTime(200);
    await press("Enter");
    await animationFrame();

    expect(getContent(el)).toBe(`<p><span style="font-size: 21px;">[test]</span></p>`);

    await insertText(editor, "a");
    await animationFrame();
    expect(getContent(el)).toBe(`<p><span style="font-size: 21px;">a[]</span></p>`);
});

test("text toolbar items should have consistent aria states", async () => {
    const { editor } = await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");
    expectConsistentAriaStates(editor);
    expectAccessibleLabels();

    await expandToolbar();
    expectConsistentAriaStates(editor);
    expectAccessibleLabels();

    // Toggling a button should update aria-pressed
    await click(".o-we-toolbar .btn[name='bold']");
    await waitFor(".btn[name='bold'][aria-pressed='true'].active");
    expectConsistentAriaStates(editor);
    expectAccessibleLabels();

    // Opening a dropdown should update aria-expanded
    await click(".o-we-toolbar .btn[name='list_selector']");
    await waitFor(".btn[name='list_selector'][aria-expanded='true'].show");
    expectConsistentAriaStates(editor);
    expectAccessibleLabels();

    // Opening a color selector should update aria-expanded
    await click(".o-we-toolbar .o-select-color-foreground");
    await waitFor(".o-select-color-foreground[aria-expanded='true'].active");
    expectConsistentAriaStates(editor);
    expectAccessibleLabels();
});

test("table toolbar items should have consistent aria states", async () => {
    const table = unformat(`
        <table class="table table-bordered o_table">
            <tbody>
                <tr>
                    <td><p>[a<br></p></td><td><p>b]<br></p></td>
                </tr>
            </tbody>
        </table>`);
    const { editor } = await setupEditor(table);
    await waitFor(".o-we-toolbar");
    expectConsistentAriaStates(editor);
    expectAccessibleLabels();

    await expandToolbar();
    expectConsistentAriaStates(editor);
    expectAccessibleLabels();
});

test("image toolbar items should have consistent aria states", async () => {
    const base64Image =
        "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAgAAAAIAQMAAAD+wSzIAAAABlBMVEX///+/v7+jQ3Y5AAAADklEQVQI12P4AIX8EAgALgAD/aNpbtEAAAAASUVORK5CYII=";

    // Mock backend image RPCs
    onRpc("/html_editor/get_image_info", async () => {
        await delay(50);
        return {
            original: { image_src: base64Image },
        };
    });

    const { editor } = await setupEditor(`<p>[<img src="${base64Image}">]</p>`);
    await waitFor(".o-we-toolbar");
    expectConsistentAriaStates(editor);
    expectAccessibleLabels();

    // Be ready if an expanded image toolbar appears
    if (queryAll(".o-we-toolbar .btn[name='expand_toolbar']").length) {
        await expandToolbar();
        expectConsistentAriaStates(editor);
        expectAccessibleLabels();
        expectAccessibleLabels();
    }
});

test("non toggle toolbar buttons should not have aria-pressed", async () => {
    await setupEditor("<p>[test]</p>");
    await waitFor(".o-we-toolbar");
    await expandToolbar();
    expect(".o-we-toolbar .btn[name='remove_format']").toHaveCount(1);
    expect(".o-we-toolbar .btn[name='remove_format']").not.toHaveAttribute("aria-pressed");
});

test("toolbar selectors aria-label should include their current value", async () => {
    await setupEditor("<h1>[test]</h1>");
    await waitFor(".o-we-toolbar");
    await expandToolbar();
    expect(".o-we-toolbar .btn[name='font_type']").toHaveAttribute(
        "aria-label",
        "Select text style: Header 1"
    );
    expect(".o-we-toolbar .btn[name='text_align']").toHaveAttribute(
        "aria-label",
        "Align text: Left align"
    );

    await contains(".o-we-toolbar [name='font_type'].dropdown-toggle").click();
    await contains(".o_font_type_selector_menu .dropdown-item:contains('Paragraph')").click();
    await waitFor(
        ".o-we-toolbar .btn[name='font_type'][aria-label='Select text style: Paragraph']"
    );

    await contains(".o-we-toolbar [name='text_align'].dropdown-toggle").click();
    await contains(".o-we-toolbar-dropdown .btn[aria-label='Center align']").click();
    await waitFor(".o-we-toolbar .btn[name='text_align'][aria-label='Align text: Center align']");
});

test("table border selectors aria-label should include their current value", async () => {
    await setupEditor(
        unformat(`
            <table class="table table-bordered o_table">
                <tbody>
                    <tr>
                        <td><p>[a<br></p></td><td><p>b]<br></p></td>
                    </tr>
                </tbody>
            </table>`)
    );
    await waitFor(".o-we-toolbar");
    expect(".o-we-toolbar .btn[name='table_border_width']").toHaveAttribute(
        "aria-label",
        /^Table border width: \d+px$/
    );
    expect(".o-we-toolbar .btn[name='table_border_style']").toHaveAttribute(
        "aria-label",
        /^Table border style: \S+/
    );
});
