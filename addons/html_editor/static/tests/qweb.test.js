import { describe, expect, runAllTimers, test } from "@odoo/hoot";
import {
    click,
    dblclick,
    manuallyDispatchProgrammaticEvent,
    queryAll,
    queryAllTexts,
    queryOne,
    select,
    waitFor,
} from "@odoo/hoot-dom";
import { animationFrame, tick } from "@odoo/hoot-mock";
import { setupEditor, testEditor } from "./_helpers/editor";
import { getContent, setContent, setSelection } from "./_helpers/selection";
import { QWebPlugin } from "@html_editor/others/qweb_plugin";
import { MAIN_PLUGINS } from "@html_editor/plugin_sets";
import { processThroughCleanForSave } from "./_helpers/dispatch";
<<<<<<< 9e3f5ee3ea8d789b9e2e291418deeb71cfbbcb70
import { expectElementCount } from "./_helpers/ui_expectations";
import { splitBlock } from "./_helpers/user_actions";
||||||| e60bd112d09b68d11ea61678a3150dc5bcb120ee
import { setColor, setFontSize, splitBlock } from "./_helpers/user_actions";
import { unformat } from "./_helpers/format";
import { contains } from "@web/../tests/web_test_helpers";
=======
import { bold, setColor, setFontSize, splitBlock } from "./_helpers/user_actions";
import { unformat } from "./_helpers/format";
import { contains } from "@web/../tests/web_test_helpers";
>>>>>>> effe47c1fd247937c6762f781f96ab9a80c8e93e

const config = { Plugins: [...MAIN_PLUGINS, QWebPlugin] };
describe("qweb picker", () => {
    test("switch selected value to t-else value", async () => {
        const { el, editor } = await setupEditor(
            `<div><t t-if="test">yes</t><t t-else="">no</t></div>`,
            { config }
        );
        expect(getContent(el)).toBe(
            '<p data-selection-placeholder=""><br></p>' +
                `<div><t t-if="test" data-oe-t-inline="true" data-oe-t-group="0" data-oe-t-selectable="true" data-oe-t-group-active="true">yes</t><t t-else="" data-oe-t-inline="true" data-oe-t-selectable="true" data-oe-t-group="0">no</t></div>` +
                '<p data-selection-placeholder=""><br></p>'
        );
        await click(queryOne(`[data-oe-t-group-active="true"]`));
        await animationFrame();
        expect(".o-we-qweb-picker").toHaveCount(1);
        expect(queryAllTexts(".o-we-qweb-picker option")).toEqual(["if: test", "else"]);
        expect(".o-we-qweb-picker select option:selected").toHaveText("if: test");

        await click(".o-we-qweb-picker select");
        await select("0,1"); // t-else
        await animationFrame();
        expect(".o-we-qweb-picker").toHaveCount(1);
        expect(".o-we-qweb-picker select option:selected").toHaveText("else");
        expect(getContent(el)).toBe(
            '<p data-selection-placeholder=""><br></p>' +
                `<div><t t-if="test" data-oe-t-inline="true" data-oe-t-group="0" data-oe-t-selectable="true">yes</t><t t-else="" data-oe-t-inline="true" data-oe-t-selectable="true" data-oe-t-group="0" data-oe-t-group-active="true">no</t></div>` +
                '<p data-selection-placeholder=""><br></p>'
        );

        processThroughCleanForSave(editor, el);
        expect(getContent(el)).toBe(`<div><t t-if="test">yes</t><t t-else="">no</t></div>`);
    });

    test("plugin's dom markers are not savable", async () => {
        const resources = {
            on_pending_mutations_staged_handlers: () => {
                expect.step("handleNewRecords");
            },
        };
        await setupEditor(`<div><t t-if="test">yes</t><t t-else="">no</t></div>`, {
            config: { ...config, resources },
        });
        expect.verifySteps([]);
    });

    test("switch selected value to the same value ", async () => {
        const { el } = await setupEditor(`<div><t t-if="test">yes</t><t t-else="">no</t></div>`, {
            config,
        });
        expect(getContent(el)).toBe(
            '<p data-selection-placeholder=""><br></p>' +
                `<div><t t-if="test" data-oe-t-inline="true" data-oe-t-group="0" data-oe-t-selectable="true" data-oe-t-group-active="true">yes</t><t t-else="" data-oe-t-inline="true" data-oe-t-selectable="true" data-oe-t-group="0">no</t></div>` +
                '<p data-selection-placeholder=""><br></p>'
        );
        await click(queryOne(`[data-oe-t-group-active="true"]`));
        await animationFrame();
        expect(".o-we-qweb-picker").toHaveCount(1);
        expect(queryAllTexts(".o-we-qweb-picker option")).toEqual(["if: test", "else"]);
        expect(".o-we-qweb-picker select option:selected").toHaveText("if: test");

        await click(".o-we-qweb-picker select");
        await select("0,0"); // t-if
        await animationFrame();
        expect(".o-we-qweb-picker").toHaveCount(1);
        expect(".o-we-qweb-picker select option:selected").toHaveText("if: test");
        expect(getContent(el)).toBe(
            '<p data-selection-placeholder=""><br></p>' +
                `<div><t t-if="test" data-oe-t-inline="true" data-oe-t-group="0" data-oe-t-selectable="true" data-oe-t-group-active="true">yes</t><t t-else="" data-oe-t-inline="true" data-oe-t-selectable="true" data-oe-t-group="0">no</t></div>` +
                '<p data-selection-placeholder=""><br></p>'
        );
    });

    test("switch selected value between each value", async () => {
        const { el } = await setupEditor(
            `<div><t t-if="test">if</t><t t-elif="test2">elif</t><t t-elif="test3">elif 3</t><t t-else="">else</t></div>`,
            { config }
        );
        expect(getContent(el)).toBe(
            '<p data-selection-placeholder=""><br></p>' +
                `<div><t t-if="test" data-oe-t-inline="true" data-oe-t-group="0" data-oe-t-selectable="true" data-oe-t-group-active="true">if</t><t t-elif="test2" data-oe-t-inline="true" data-oe-t-selectable="true" data-oe-t-group="0">elif</t><t t-elif="test3" data-oe-t-inline="true" data-oe-t-selectable="true" data-oe-t-group="0">elif 3</t><t t-else="" data-oe-t-inline="true" data-oe-t-selectable="true" data-oe-t-group="0">else</t></div>` +
                '<p data-selection-placeholder=""><br></p>'
        );
        await click(queryOne(`[data-oe-t-group-active="true"]`));
        await animationFrame();
        expect(".o-we-qweb-picker").toHaveCount(1);
        expect(queryAllTexts(".o-we-qweb-picker option")).toEqual([
            "if: test",
            "elif: test2",
            "elif: test3",
            "else",
        ]);
        expect(".o-we-qweb-picker select option:selected").toHaveText("if: test");

        await click(".o-we-qweb-picker select");
        await select("0,1"); // t-elif test2
        await animationFrame();
        expect(".o-we-qweb-picker").toHaveCount(1);
        expect(".o-we-qweb-picker select option:selected").toHaveText("elif: test2");
        expect(getContent(el)).toBe(
            '<p data-selection-placeholder=""><br></p>' +
                `<div><t t-if="test" data-oe-t-inline="true" data-oe-t-group="0" data-oe-t-selectable="true">if</t><t t-elif="test2" data-oe-t-inline="true" data-oe-t-selectable="true" data-oe-t-group="0" data-oe-t-group-active="true">elif</t><t t-elif="test3" data-oe-t-inline="true" data-oe-t-selectable="true" data-oe-t-group="0">elif 3</t><t t-else="" data-oe-t-inline="true" data-oe-t-selectable="true" data-oe-t-group="0">else</t></div>` +
                '<p data-selection-placeholder=""><br></p>'
        );

        await click(".o-we-qweb-picker select");
        await select("0,2"); // t-elif test2
        await animationFrame();
        expect(".o-we-qweb-picker").toHaveCount(1);
        expect(".o-we-qweb-picker select option:selected").toHaveText("elif: test3");
        expect(getContent(el)).toBe(
            '<p data-selection-placeholder=""><br></p>' +
                `<div><t t-if="test" data-oe-t-inline="true" data-oe-t-group="0" data-oe-t-selectable="true">if</t><t t-elif="test2" data-oe-t-inline="true" data-oe-t-selectable="true" data-oe-t-group="0">elif</t><t t-elif="test3" data-oe-t-inline="true" data-oe-t-selectable="true" data-oe-t-group="0" data-oe-t-group-active="true">elif 3</t><t t-else="" data-oe-t-inline="true" data-oe-t-selectable="true" data-oe-t-group="0">else</t></div>` +
                '<p data-selection-placeholder=""><br></p>'
        );

        await click(".o-we-qweb-picker select");
        await select("0,3"); // t-else
        await animationFrame();
        expect(".o-we-qweb-picker").toHaveCount(1);
        expect(".o-we-qweb-picker select option:selected").toHaveText("else");
        expect(getContent(el)).toBe(
            '<p data-selection-placeholder=""><br></p>' +
                `<div><t t-if="test" data-oe-t-inline="true" data-oe-t-group="0" data-oe-t-selectable="true">if</t><t t-elif="test2" data-oe-t-inline="true" data-oe-t-selectable="true" data-oe-t-group="0">elif</t><t t-elif="test3" data-oe-t-inline="true" data-oe-t-selectable="true" data-oe-t-group="0">elif 3</t><t t-else="" data-oe-t-inline="true" data-oe-t-selectable="true" data-oe-t-group="0" data-oe-t-group-active="true">else</t></div>` +
                '<p data-selection-placeholder=""><br></p>'
        );
    });

    test("switch selected value with multi group", async () => {
        const { el } = await setupEditor(
            `<div><t t-if="test">yes</t><t t-else="">no</t><t t-if="test2">hello</t><t t-else="">bye</t></div>`,
            { config }
        );
        expect(getContent(el)).toBe(
            '<p data-selection-placeholder=""><br></p>' +
                `<div><t t-if="test" data-oe-t-inline="true" data-oe-t-group="0" data-oe-t-selectable="true" data-oe-t-group-active="true">yes</t><t t-else="" data-oe-t-inline="true" data-oe-t-selectable="true" data-oe-t-group="0">no</t><t t-if="test2" data-oe-t-inline="true" data-oe-t-group="1" data-oe-t-selectable="true" data-oe-t-group-active="true">hello</t><t t-else="" data-oe-t-inline="true" data-oe-t-selectable="true" data-oe-t-group="1">bye</t></div>` +
                '<p data-selection-placeholder=""><br></p>'
        );
        expect('[data-oe-t-group-active="true"]').toHaveCount(2);

        await click(queryOne(`[data-oe-t-group="1"][data-oe-t-group-active="true"]`));
        await animationFrame();
        expect(".o-we-qweb-picker").toHaveCount(1);
        expect(queryAllTexts(".o-we-qweb-picker option")).toEqual(["if: test2", "else"]);
        expect(".o-we-qweb-picker select option:selected").toHaveText("if: test2");

        await click(".o-we-qweb-picker select");
        await select("0,1"); // t-else
        await animationFrame();
        expect(".o-we-qweb-picker").toHaveCount(1);
        expect(".o-we-qweb-picker select option:selected").toHaveText("else");
        expect(getContent(el)).toBe(
            '<p data-selection-placeholder=""><br></p>' +
                `<div><t t-if="test" data-oe-t-inline="true" data-oe-t-group="0" data-oe-t-selectable="true" data-oe-t-group-active="true">yes</t><t t-else="" data-oe-t-inline="true" data-oe-t-selectable="true" data-oe-t-group="0">no</t><t t-if="test2" data-oe-t-inline="true" data-oe-t-group="1" data-oe-t-selectable="true">hello</t><t t-else="" data-oe-t-inline="true" data-oe-t-selectable="true" data-oe-t-group="1" data-oe-t-group-active="true">bye</t></div>` +
                '<p data-selection-placeholder=""><br></p>'
        );
    });

    test("click outside to close it", async () => {
        const { el } = await setupEditor(`<div><t t-if="test">yes</t><t t-else="">no</t></div>`, {
            config,
        });
        expect(getContent(el)).toBe(
            '<p data-selection-placeholder=""><br></p>' +
                `<div><t t-if="test" data-oe-t-inline="true" data-oe-t-group="0" data-oe-t-selectable="true" data-oe-t-group-active="true">yes</t><t t-else="" data-oe-t-inline="true" data-oe-t-selectable="true" data-oe-t-group="0">no</t></div>` +
                '<p data-selection-placeholder=""><br></p>'
        );

        // Open picker
        await click(queryOne(`[data-oe-t-group-active="true"]`));
        await animationFrame();
        expect(".o-we-qweb-picker").toHaveCount(1);

        // Click outside to close the picker
        await click(el.querySelector("div"));
        await animationFrame();
        expect(".o-we-qweb-picker").toHaveCount(0);
    });

    test("select value on branch node multi level", async () => {
        const { el } = await setupEditor(
            `<div><t t-if="test"><t t-if="sub-test">Sub if</t><t t-else="">Sub Else</t></t><t t-else="">Else</t></div>`,
            {
                config,
            }
        );
        expect(getContent(el)).toBe(
            '<p data-selection-placeholder=""><br></p>' +
                `<div><t t-if="test" data-oe-t-inline="true" data-oe-t-group="0" data-oe-t-selectable="true" data-oe-t-group-active="true"><t t-if="sub-test" data-oe-t-inline="true" data-oe-t-group="1" data-oe-t-selectable="true" data-oe-t-group-active="true">Sub if</t><t t-else="" data-oe-t-inline="true" data-oe-t-selectable="true" data-oe-t-group="1">Sub Else</t></t><t t-else="" data-oe-t-inline="true" data-oe-t-selectable="true" data-oe-t-group="0">Else</t></div>` +
                '<p data-selection-placeholder=""><br></p>'
        );

        // Open picker on sub condition
        await click(queryAll(`[data-oe-t-group-active="true"]`)[1]);
        await animationFrame();
        expect(".o-we-qweb-picker").toHaveCount(1);
        expect(".o-we-qweb-picker select").toHaveCount(2);
        expect(queryAllTexts(".o-we-qweb-picker select:first option")).toEqual([
            "if: test",
            "else",
        ]);
        expect(".o-we-qweb-picker select:first option:selected").toHaveText("if: test");
        expect(queryAllTexts(".o-we-qweb-picker select:last option")).toEqual([
            "if: sub-test",
            "else",
        ]);
        expect(".o-we-qweb-picker select:last option:selected").toHaveText("if: sub-test");

        // Select t-else on sub condition
        await click(".o-we-qweb-picker select:last");
        await select("1,1"); // sub t-else
        await animationFrame();
        expect(".o-we-qweb-picker").toHaveCount(1);
        expect(".o-we-qweb-picker select").toHaveCount(2);
        expect(queryAllTexts(".o-we-qweb-picker select:first option")).toEqual([
            "if: test",
            "else",
        ]);
        expect(".o-we-qweb-picker select:first option:selected").toHaveText("if: test");
        expect(queryAllTexts(".o-we-qweb-picker select:last option")).toEqual([
            "if: sub-test",
            "else",
        ]);
        expect(".o-we-qweb-picker select:last option:selected").toHaveText("else");

        // Select t-else on main condition
        await click(".o-we-qweb-picker select:first");
        await select("0,1"); // t-else
        await animationFrame();
        expect(".o-we-qweb-picker").toHaveCount(1);
        expect(".o-we-qweb-picker select").toHaveCount(1);
        expect(".o-we-qweb-picker select option:selected").toHaveText("else");
        expect(queryAllTexts(".o-we-qweb-picker select option")).toEqual(["if: test", "else"]);
    });
});

test("show t-out expression in picker on click", async () => {
    const { el } = await setupEditor(`<div><t t-out="test">Hello</t></div>`, {
        config,
    });
    expect(getContent(el)).toBe(
        '<p data-selection-placeholder=""><br></p>' +
            `<div><t t-out="test" data-oe-t-inline="true" data-oe-protected="true" contenteditable="false">Hello</t></div>` +
            '<p data-selection-placeholder=""><br></p>'
    );
    await click(queryOne(`[t-out]`));
    await expectElementCount(".o-we-qweb-picker", 1);
    expect(queryOne(".o-we-qweb-picker div")).toHaveText("t-out: test");
});

test("show t-field expression in picker on click", async () => {
    const { el } = await setupEditor(`<div><t t-field="test">Hello</t></div>`, {
        config,
    });
    expect(getContent(el)).toBe(
        '<p data-selection-placeholder=""><br></p>' +
            `<div><t t-field="test" data-oe-t-inline="true" data-oe-protected="true" contenteditable="false">Hello</t></div>` +
            '<p data-selection-placeholder=""><br></p>'
    );
    await click(queryOne(`[t-field]`));
    await expectElementCount(".o-we-qweb-picker", 1);
    expect(queryOne(".o-we-qweb-picker div")).toHaveText("t-field: test");
});

test("select text inside t-out", async () => {
    const { el } = await setupEditor(`<div><t t-out="test">Hello</t></div>`, {
        config,
    });
    expect(getContent(el)).toBe(
        '<p data-selection-placeholder=""><br></p>' +
            `<div><t t-out="test" data-oe-t-inline="true" data-oe-protected="true" contenteditable="false">Hello</t></div>` +
            '<p data-selection-placeholder=""><br></p>'
    );

    setSelection({ anchorNode: el.querySelector("t[t-out]").childNodes[0], anchorOffset: 1 });

    await tick();
    expect(getContent(el)).toBe(
        '<p data-selection-placeholder=""><br></p>' +
            `<div><t t-out="test" data-oe-t-inline="true" data-oe-protected="true" contenteditable="false">H[]ello</t></div>` +
            '<p data-selection-placeholder=""><br></p>'
    );
    await dblclick("t");
    expect(getContent(el)).toBe(
        '<p data-selection-placeholder=""><br></p>' +
            `<div>[<t t-out="test" data-oe-t-inline="true" data-oe-protected="true" contenteditable="false">Hello</t>]</div>` +
            '<p data-selection-placeholder=""><br></p>'
    );
});

test("select text inside t-field", async () => {
    const { el } = await setupEditor(`<div><t t-field="test">Hello</t></div>`, {
        config,
    });
    expect(getContent(el)).toBe(
        '<p data-selection-placeholder=""><br></p>' +
            `<div><t t-field="test" data-oe-t-inline="true" data-oe-protected="true" contenteditable="false">Hello</t></div>` +
            '<p data-selection-placeholder=""><br></p>'
    );

    setSelection({ anchorNode: el.querySelector("t[t-field]").childNodes[0], anchorOffset: 1 });

    await tick();
    expect(getContent(el)).toBe(
        '<p data-selection-placeholder=""><br></p>' +
            `<div><t t-field="test" data-oe-t-inline="true" data-oe-protected="true" contenteditable="false">H[]ello</t></div>` +
            '<p data-selection-placeholder=""><br></p>'
    );
    await dblclick("t");
    expect(getContent(el)).toBe(
        '<p data-selection-placeholder=""><br></p>' +
            `<div>[<t t-field="test" data-oe-t-inline="true" data-oe-protected="true" contenteditable="false">Hello</t>]</div>` +
            '<p data-selection-placeholder=""><br></p>'
    );
});

test("triple click on a line starting with a t-out selects the whole line", async () => {
    const { el } = await setupEditor(`<p><t t-out="test">Hello</t> wor[]ld</p>`, { config });
    const p = el.querySelector("p");
    manuallyDispatchProgrammaticEvent(p, "mousedown", { detail: 3 });
    manuallyDispatchProgrammaticEvent(p, "click", { detail: 3 });
    await animationFrame();
    expect(getContent(el)).toBe(
        `<p><t t-out="test" data-oe-t-inline="true" data-oe-protected="true" contenteditable="false">[Hello</t> world]</p>`
    );
});

test("cleaning removes content editable", async () => {
    const { el, editor } = await setupEditor(
        `
        <div>
            <t t-field="test">Hello</t>
            <t t-out="test">Hello</t>
            <t t-out="test">Hello</t>
            <t t-raw="test">Hello</t>
        </div>`,
        {
            config: { Plugins: config.Plugins.filter((plugin) => plugin.id !== "editorVersion") },
        }
    );
    expect(getContent(el)).toBe(`
        <p data-selection-placeholder=""><br></p><div>
            <t t-field="test" data-oe-t-inline="true" data-oe-protected="true" contenteditable="false">Hello</t>
            <t t-out="test" data-oe-t-inline="true" data-oe-protected="true" contenteditable="false">Hello</t>
            <t t-out="test" data-oe-t-inline="true" data-oe-protected="true" contenteditable="false">Hello</t>
            <t t-raw="test" data-oe-t-inline="true" data-oe-protected="true" contenteditable="false">Hello</t>
        </div><p data-selection-placeholder=""><br></p>`);

    expect(editor.getContent()).toBe(`
        <div>
            <t t-field="test">Hello</t>
            <t t-out="test">Hello</t>
            <t t-out="test">Hello</t>
            <t t-raw="test">Hello</t>
        </div>`);
});

test("cleaning does not remove t-out links", async () => {
    const { el, editor } = await setupEditor(
        `
        <ul>
            <li><a href="xyz" t-out="xyz"/></li>
        </ul>
    `,
        { config }
    );
    expect(el.innerHTML.trim().replace(/\s+/g, " ")).toBe(
        `<ul> <li><a href="xyz" t-out="xyz" data-oe-protected="true" contenteditable="false"></a></li> </ul>`
    );
    expect(editor.getContent().trim().replace(/\s+/g, " ")).toBe(
        '<ul> <li><a href="xyz" t-out="xyz"></a></li> </ul>'
    );
});

test("formatting toolbar items are disabled on t-att-class and t-att-style (and their format counterparts)", async () => {
    const { el } = await setupEditor(`<p>[<t>foo</t>]</p>`, {
        config,
    });

    await waitFor(".o-we-toolbar button[name=expand_toolbar]");
    await click(".o-we-toolbar button[name=expand_toolbar]");
    await waitFor("button[name=remove_format]");

    expect(`button[name="bold"]`).not.toHaveAttribute("disabled");
    expect(`button[name="italic"]`).not.toHaveAttribute("disabled");
    expect(`button[name="underline"]`).not.toHaveAttribute("disabled");
    expect(`button[name="strikethrough"]`).not.toHaveAttribute("disabled");
    expect(`button[name="font_type"]`).not.toHaveAttribute("disabled");
    expect(`button[name="font_family"]`).not.toHaveAttribute("disabled");
    expect(`button[name="font_size"]`).not.toHaveAttribute("disabled");
    expect(`button[title="Apply Font Color"]`).not.toHaveAttribute("disabled");
    expect(`button[title="Apply Background Color"]`).not.toHaveAttribute("disabled");
    expect(`button[name="link"]`).not.toHaveAttribute("disabled");

    setContent(el, `<p>[<t t-att-class="expr_class">foo</t>]</p>`);
    await animationFrame();
    await runAllTimers();
    await waitFor("button[name=remove_format]");

    expect(`button[name="font_type"]`).toHaveAttribute("disabled");
    expect(`button[name="font_family"]`).toHaveAttribute("disabled");
    expect(`button[title="Apply Font Color"]`).toHaveAttribute("disabled");
    expect(`button[title="Apply Background Color"]`).toHaveAttribute("disabled");
    expect(`button[name="link"]`).toHaveAttribute("disabled");

    // These buttons are hidden since the command is not available
    expect(`button[name="bold"]`).toHaveCount(0);
    expect(`button[name="italic"]`).toHaveCount(0);
    expect(`button[name="underline"]`).toHaveCount(0);
    expect(`button[name="strikethrough"]`).toHaveCount(0);
    expect(`button[name="font_size"]`).toHaveCount(0);
});

test("should not split a t-else element without value", async () => {
    await testEditor({
        contentBefore: `<div t-if="test">a</div><div t-else="">b[]c</div>`,
        stepFunction: splitBlock,
        contentAfter: `<div t-if="test">a</div><div t-else="">b<br>[]c</div>`,
        config,
    });
});
<<<<<<< 9e3f5ee3ea8d789b9e2e291418deeb71cfbbcb70
||||||| e60bd112d09b68d11ea61678a3150dc5bcb120ee

test("should not apply font tag to t nodes (protects if else nodes separation)", async () => {
    const { editor, el } = await setupEditor(
        unformat(`[
            <p>
                <t t-if="object.partner_id.parent_id">
                   <t t-out="object.partner_id.parent_id.name or ''">Azure Interior</t>
                </t>
                <t t-else="">
                    <t t-out="object.partner_id.name or ''">Brandon Freeman</t>
                </t>
            </p>
        ]`),
        { config }
    );
    expect(getContent(el)).toBe(
        unformat(`[
            <p>
                <t t-if="object.partner_id.parent_id" data-oe-t-inline="true" data-oe-t-group="0" data-oe-t-selectable="true" data-oe-t-group-active="true">
                    <t t-out="object.partner_id.parent_id.name or ''" data-oe-t-inline="true" data-oe-protected="true" contenteditable="false">Azure Interior</t>
                </t>
                <t t-else="" data-oe-t-inline="true" data-oe-t-selectable="true" data-oe-t-group="0">
                    <t t-out="object.partner_id.name or ''" data-oe-t-inline="true" data-oe-protected="true" contenteditable="false">Brandon Freeman</t>
                </t>
            </p>
        ]`)
    );
    setColor("red", "color")(editor);
    expect(getContent(el)).toBe(
        unformat(`[
            <p>
                <t t-if="object.partner_id.parent_id" data-oe-t-inline="true" data-oe-t-group="1" data-oe-t-selectable="true" data-oe-t-group-active="true">
                    <font style="color: red;">
                        <t t-out="object.partner_id.parent_id.name or ''" data-oe-t-inline="true" data-oe-protected="true" contenteditable="false">Azure Interior</t>
                    </font>
                </t>
                <t t-else="" data-oe-t-inline="true" data-oe-t-selectable="true" data-oe-t-group="1">
                    <font style="color: red;">
                        <t t-out="object.partner_id.name or ''" data-oe-t-inline="true" data-oe-protected="true" contenteditable="false">Brandon Freeman</t>
                    </font>
                </t>
            </p>
        ]`)
    );
});

test("toolbar should show bold state of a selected bold t-field and be able to unbold it", async () => {
    const { el } = await setupEditor(
        `<div>[<div t-field="doc.client_order_ref">SO0000</div>]</div>`,
        { config }
    );
    await waitFor(".o-we-toolbar");
    expect(".btn[name='bold']").not.toHaveClass("active");

    await contains(".btn[name='bold']").click();
    const field = el.querySelector("[t-field]");
    expect(field.style.fontWeight).toBe("bolder");
    await waitFor(".btn[name='bold'].active");
    expect(".btn[name='bold']").toHaveClass("active");

    await contains(".btn[name='bold']").click();
    expect(field.style.fontWeight).toBe("");
    await waitFor(".btn[name='bold']:not(.active)");
    expect(".btn[name='bold']").not.toHaveClass("active");
});
=======

test("should not apply font tag to t nodes (protects if else nodes separation)", async () => {
    const { editor, el } = await setupEditor(
        unformat(`[
            <p>
                <t t-if="object.partner_id.parent_id">
                   <t t-out="object.partner_id.parent_id.name or ''">Azure Interior</t>
                </t>
                <t t-else="">
                    <t t-out="object.partner_id.name or ''">Brandon Freeman</t>
                </t>
            </p>
        ]`),
        { config }
    );
    expect(getContent(el)).toBe(
        unformat(`[
            <p>
                <t t-if="object.partner_id.parent_id" data-oe-t-inline="true" data-oe-t-group="0" data-oe-t-selectable="true" data-oe-t-group-active="true">
                    <t t-out="object.partner_id.parent_id.name or ''" data-oe-t-inline="true" data-oe-protected="true" contenteditable="false">Azure Interior</t>
                </t>
                <t t-else="" data-oe-t-inline="true" data-oe-t-selectable="true" data-oe-t-group="0">
                    <t t-out="object.partner_id.name or ''" data-oe-t-inline="true" data-oe-protected="true" contenteditable="false">Brandon Freeman</t>
                </t>
            </p>
        ]`)
    );
    setColor("red", "color")(editor);
    expect(getContent(el)).toBe(
        unformat(`[
            <p>
                <t t-if="object.partner_id.parent_id" data-oe-t-inline="true" data-oe-t-group="1" data-oe-t-selectable="true" data-oe-t-group-active="true">
                    <font style="color: red;">
                        <t t-out="object.partner_id.parent_id.name or ''" data-oe-t-inline="true" data-oe-protected="true" contenteditable="false">Azure Interior</t>
                    </font>
                </t>
                <t t-else="" data-oe-t-inline="true" data-oe-t-selectable="true" data-oe-t-group="1">
                    <font style="color: red;">
                        <t t-out="object.partner_id.name or ''" data-oe-t-inline="true" data-oe-protected="true" contenteditable="false">Brandon Freeman</t>
                    </font>
                </t>
            </p>
        ]`)
    );
});

test("toolbar should show bold state of a selected bold t-field and be able to unbold it", async () => {
    const { el } = await setupEditor(
        `<div>[<div t-field="doc.client_order_ref">SO0000</div>]</div>`,
        { config }
    );
    await waitFor(".o-we-toolbar");
    expect(".btn[name='bold']").not.toHaveClass("active");

    await contains(".btn[name='bold']").click();
    const field = el.querySelector("[t-field]");
    expect(field.style.fontWeight).toBe("bolder");
    await waitFor(".btn[name='bold'].active");
    expect(".btn[name='bold']").toHaveClass("active");

    await contains(".btn[name='bold']").click();
    expect(field.style.fontWeight).toBe("");
    await waitFor(".btn[name='bold']:not(.active)");
    expect(".btn[name='bold']").not.toHaveClass("active");
});
describe("formatting QWeb conditional branches (t-if, t-elif, t-else)", () => {
    describe("font size", () => {
        test("formatting `t-if` also wraps multiple `t-elif` and the `t-else`", async () => {
            await testEditor({
                contentBefore: `<p>[<t t-if="a" t-out="a">A</t>]<t t-elif="b" t-out="b">B</t><t t-elif="c" t-out="c">C</t><t t-else="" t-out="d">D</t></p>`,
                stepFunction: (editor) => setFontSize("12px")(editor),
                contentAfter: `<p><span style="font-size: 12px;">[<t t-if="a" t-out="a">A</t>]<t t-elif="b" t-out="b">B</t><t t-elif="c" t-out="c">C</t><t t-else="" t-out="d">D</t></span></p>`,
                config,
            });
        });

        test("formatting `t-else` after multiple `t-elif` wraps the whole group", async () => {
            await testEditor({
                contentBefore: `<p><t t-if="a" t-out="a">A</t><t t-elif="b" t-out="b">B</t><t t-elif="c" t-out="c">C</t>[<t t-else="" t-out="d">D</t>]</p>`,
                stepFunction: (editor) => setFontSize("12px")(editor),
                contentAfter: `<p><span style="font-size: 12px;"><t t-if="a" t-out="a">A</t><t t-elif="b" t-out="b">B</t><t t-elif="c" t-out="c">C</t>[<t t-else="" t-out="d">D</t></span>]</p>`,
                config,
            });
        });

        test("formatting the first group leaves the second group outside the wrapper", async () => {
            await testEditor({
                contentBefore: `<p>[<t t-if="a" t-out="a">A</t>]<t t-else="" t-out="b">B</t><t t-if="c" t-out="c">C</t><t t-else="" t-out="d">D</t></p>`,
                stepFunction: (editor) => setFontSize("12px")(editor),
                contentAfter: `<p><span style="font-size: 12px;">[<t t-if="a" t-out="a">A</t>]<t t-else="" t-out="b">B</t></span><t t-if="c" t-out="c">C</t><t t-else="" t-out="d">D</t></p>`,
                config,
            });
        });

        test("removing it restores `t-if` and `t-else` without any wrapper", async () => {
            await testEditor({
                contentBefore: `<p>[<t t-if="cond" t-out="a">A</t>]<t t-else="" t-out="b">B</t></p>`,
                stepFunction: (editor) => {
                    setFontSize("12px")(editor);
                    setFontSize("")(editor);
                },
                contentAfter: `<p>[<t t-if="cond" t-out="a">A</t>]<t t-else="" t-out="b">B</t></p>`,
                config,
            });
        });

        test("formatting the middle of three consecutive `t-if` wraps only that one", async () => {
            await testEditor({
                contentBefore: `<p><t t-if="a" t-out="a">A</t>[<t t-if="b" t-out="b">B</t>]<t t-if="c" t-out="c">C</t></p>`,
                stepFunction: (editor) => setFontSize("12px")(editor),
                contentAfter: `<p><t t-if="a" t-out="a">A</t><span style="font-size: 12px;">[<t t-if="b" t-out="b">B</t></span>]<t t-if="c" t-out="c">C</t></p>`,
                config,
            });
        });

        test("formatting `t-else` does not wrap a following `t-if`", async () => {
            await testEditor({
                contentBefore: `<p><t t-if="a" t-out="a">A</t>[<t t-else="" t-out="b">B</t>]<t t-if="c" t-out="c">C</t></p>`,
                stepFunction: (editor) => setFontSize("12px")(editor),
                contentAfter: `<p><span style="font-size: 12px;"><t t-if="a" t-out="a">A</t>[<t t-else="" t-out="b">B</t></span>]<t t-if="c" t-out="c">C</t></p>`,
                config,
            });
        });

        test("formatting the `t-else` of a second group does not reach into the first group", async () => {
            await testEditor({
                contentBefore: `<p><t t-if="a" t-out="a">A</t><t t-else="" t-out="b">B</t><t t-if="c" t-out="c">C</t>[<t t-else="" t-out="d">D</t>]</p>`,
                stepFunction: (editor) => setFontSize("12px")(editor),
                contentAfter: `<p><t t-if="a" t-out="a">A</t><t t-else="" t-out="b">B</t><span style="font-size: 12px;"><t t-if="c" t-out="c">C</t>[<t t-else="" t-out="d">D</t></span>]</p>`,
                config,
            });
        });

        test("formatting `t-elif` does not wrap a following `t-if` group", async () => {
            await testEditor({
                contentBefore: `<p><t t-if="a" t-out="a">A</t>[<t t-elif="b" t-out="b">B</t>]<t t-else="" t-out="c">C</t><t t-if="d" t-out="d">D</t><t t-else="" t-out="e">E</t></p>`,
                stepFunction: (editor) => setFontSize("12px")(editor),
                contentAfter: `<p><span style="font-size: 12px;"><t t-if="a" t-out="a">A</t>[<t t-elif="b" t-out="b">B</t>]<t t-else="" t-out="c">C</t></span><t t-if="d" t-out="d">D</t><t t-else="" t-out="e">E</t></p>`,
                config,
            });
        });

        test("a selection spanning two groups wraps all nodes of both groups", async () => {
            await testEditor({
                contentBefore: `<p><t t-if="a" t-out="a">A</t>[<t t-else="" t-out="b">B</t><t t-if="c" t-out="c">C</t>]<t t-else="" t-out="d">D</t></p>`,
                stepFunction: (editor) => setFontSize("12px")(editor),
                contentAfter: `<p><span style="font-size: 12px;"><t t-if="a" t-out="a">A</t>[<t t-else="" t-out="b">B</t><t t-if="c" t-out="c">C</t>]<t t-else="" t-out="d">D</t></span></p>`,
                config,
            });
        });
    });

    describe("bold", () => {
        test("formatting `t-elif` wraps the whole group (`t-if`, `t-elif`, `t-else`)", async () => {
            await testEditor({
                contentBefore: `<p><t t-if="a" t-out="a">A</t>[<t t-elif="b" t-out="b">B</t>]<t t-else="" t-out="c">C</t></p>`,
                stepFunction: (editor) => bold(editor),
                contentAfter: `<p><strong><t t-if="a" t-out="a">A</t>[<t t-elif="b" t-out="b">B</t>]<t t-else="" t-out="c">C</t></strong></p>`,
                config,
            });
        });

        test("toggling it off restores `t-if` and `t-else` without any wrapper", async () => {
            await testEditor({
                contentBefore: `<p>[<t t-if="a" t-out="a">A</t>]<t t-else="" t-out="b">B</t></p>`,
                stepFunction: (editor) => {
                    bold(editor);
                    bold(editor);
                },
                contentAfter: `<p>[<t t-if="a" t-out="a">A</t>]<t t-else="" t-out="b">B</t></p>`,
                config,
            });
        });
    });

    describe("color", () => {
        test("formatting `t-elif` wraps the whole group (`t-if`, `t-elif`, `t-else`)", async () => {
            await testEditor({
                contentBefore: `<p><t t-if="a" t-out="a">A</t>[<t t-elif="b" t-out="b">B</t>]<t t-else="" t-out="c">C</t></p>`,
                stepFunction: (editor) => setColor("red", "color")(editor),
                contentAfter: `<p><font style="color: red;"><t t-if="a" t-out="a">A</t>[<t t-elif="b" t-out="b">B</t>]<t t-else="" t-out="c">C</t></font></p>`,
                config,
            });
        });

        test("removing it restores `t-if` and `t-else` without any wrapper", async () => {
            await testEditor({
                contentBefore: `<p>[<t t-if="a" t-out="a">A</t>]<t t-else="" t-out="b">B</t></p>`,
                stepFunction: (editor) => {
                    setColor("red", "color")(editor);
                    setColor("", "color")(editor);
                },
                contentAfter: `<p>[<t t-if="a" t-out="a">A</t>]<t t-else="" t-out="b">B</t></p>`,
                config,
            });
        });
    });

    describe("background color", () => {
        test("formatting `t-if` also wraps its `t-else`", async () => {
            await testEditor({
                contentBefore: `<p>[<t t-if="a" t-out="a">A</t>]<t t-else="" t-out="b">B</t></p>`,
                stepFunction: (editor) => setColor("red", "backgroundColor")(editor),
                contentAfter: `<p><font style="background-color: red;">[<t t-if="a" t-out="a">A</t>]<t t-else="" t-out="b">B</t></font></p>`,
                config,
            });
        });
    });
});
>>>>>>> effe47c1fd247937c6762f781f96ab9a80c8e93e
