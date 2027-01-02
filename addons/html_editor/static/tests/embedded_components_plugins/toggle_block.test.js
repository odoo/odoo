import { test, describe, beforeEach, expect } from "@odoo/hoot";
import { setupEditor } from "../_helpers/editor";
import { unformat } from "../_helpers/format";
import { getContent, setContent } from "../_helpers/selection";
import {
    commit,
    deleteBackward,
    deleteForward,
    insertText,
    keydownShiftTab,
    keydownTab,
    splitBlock,
    switchDirection,
} from "../_helpers/user_actions";
import { contains, patchWithCleanup } from "@web/../tests/web_test_helpers";
import {
    EmbeddedToggleBlockComponent,
    toggleBlockEmbedding,
} from "@html_editor/others/embedded_components/core/toggle_block/toggle_block";
import { onMounted } from "@odoo/owl";
import { animationFrame, press, queryOne, tick, waitFor } from "@odoo/hoot-dom";
import { browser } from "@web/core/browser/browser";
import { EmbeddedComponentPlugin } from "@html_editor/others/embedded_component_plugin";
import { ToggleBlockPlugin } from "@html_editor/others/embedded_components/plugins/toggle_block_plugin/toggle_block_plugin";
import { parseHTML } from "@html_editor/utils/html";

let embeddedToggleMountedPromise;

function getConfig(components) {
    return {
        includePlugins: [EmbeddedComponentPlugin, ToggleBlockPlugin],
        resources: {
            embedded_components: components,
        },
    };
}

beforeEach(() => {
    embeddedToggleMountedPromise = Promise.withResolvers();
    patchWithCleanup(EmbeddedToggleBlockComponent.prototype, {
        setup() {
            super.setup();
            onMounted(() => {
                embeddedToggleMountedPromise.resolve();
            });
        },
    });
});

describe("deleteBackward applied to toggle", () => {
    test("toggle open, after toggle: should append to content", async () => {
        browser.sessionStorage.setItem(`html_editor.ToggleBlock1.showContent`, "true");
        const { editor, el } = await setupEditor(
            unformat(
                `<p><br></p>
                <div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "1" }' contenteditable="false">
                    <div data-embedded-editable="title">
                        <p>Hello World</p>
                    </div>
                    <div data-embedded-editable="content">
                        <p>asdf</p>
                    </div>
                </div>
                <p>[]stuff</p>
            `
            ),
            {
                config: getConfig([toggleBlockEmbedding]),
            }
        );
        await embeddedToggleMountedPromise.promise;
        deleteBackward(editor);
        expect(getContent(el)).toBe(
            unformat(`
                <p><br></p>
                <div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "1" }' contenteditable="false">
                    <div class="d-flex flex-row align-items-center">
                        <button data-available-offline="" aria-label="Toggle block" class="btn p-0 border-0 align-items-center justify-content-center btn-light" type="button">
                            <i class="oi align-self-center" data-icon="arrow_drop_down"></i>
                        </button>
                        <div class="flex-fill ms-1">
                            <div data-embedded-editable="title" data-oe-protected="false" contenteditable="true">
                                <p>Hello World</p>
                            </div>
                        </div>
                    </div>
                    <div class="ps-4 ms-1">
                        <div data-embedded-editable="content" data-oe-protected="false" contenteditable="true">
                            <p>asdf[]stuff</p>
                        </div>
                    </div>
                </div>
                <p data-selection-placeholder=""><br></p>`)
        );
    });
    test("delete paragraph not direct child of content should not create new paragraph after toggle block", async () => {
        browser.sessionStorage.setItem(`html_editor.ToggleBlock1.showContent`, "true");
        const { editor, el } = await setupEditor(
            unformat(
                `<div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "1" }' contenteditable="false">
                    <div data-embedded-editable="title">
                        <p>Hello World</p>
                    </div>
                    <div data-embedded-editable="content">
                        <table class="table table-bordered o_table">
                            <tbody>
                                <tr>
                                    <td>
                                        <div class="o-paragraph">abc</div>
                                        <div class="o-paragraph"><br>[]</div>
                                    </td>
                                </tr>
                            </tbody>
                        </table>
                    </div>
                </div>`
            ),
            {
                config: getConfig([toggleBlockEmbedding]),
            }
        );
        await embeddedToggleMountedPromise;
        deleteBackward(editor);
        expect(getContent(el)).toBe(
            unformat(`<p data-selection-placeholder=""><br></p>
                    <div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "1" }' contenteditable="false">
                        <div class="d-flex flex-row align-items-center">
                            <button data-available-offline="" aria-label="Toggle block" class="btn p-0 border-0 align-items-center justify-content-center btn-light" type="button">
                                <i class="oi align-self-center" data-icon="arrow_drop_down"></i>
                            </button>
                            <div class="flex-fill ms-1">
                                <div data-embedded-editable="title" data-oe-protected="false" contenteditable="true">
                                    <p>Hello World</p>
                                </div>
                            </div>
                        </div>
                        <div class="ps-4 ms-1">
                            <div data-embedded-editable="content" data-oe-protected="false" contenteditable="true">
                                <p data-selection-placeholder=""><br></p>
                                <div class="o_table_wrapper"><table class="table table-bordered o_table">
                                    <tbody>
                                        <tr>
                                            <td>
                                                <div class="o-paragraph">abc[]</div>
                                            </td>
                                        </tr>
                                    </tbody>
                                </table></div>
                                <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
                            </div>
                        </div>
                    </div>
                    <p data-selection-placeholder=""><br></p>`)
        );
    });
    test("toggle closed, after toggle: should append to title", async () => {
        const { editor, el } = await setupEditor(
            unformat(
                `<p><br></p>
                <div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "1" }' contenteditable="false">
                    <div data-embedded-editable="title">
                        <p>Hello World</p>
                    </div>
                    <div data-embedded-editable="content">
                        <p>asdf</p>
                    </div>
                </div>
                <p>[]stuff</p>
            `
            ),
            {
                config: getConfig([toggleBlockEmbedding]),
            }
        );
        await embeddedToggleMountedPromise.promise;
        deleteBackward(editor);
        expect(getContent(el)).toBe(
            unformat(`
            <p><br></p>
                <div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "1" }' contenteditable="false">
                    <div class="d-flex flex-row align-items-center">
                        <button data-available-offline="" aria-label="Toggle block" class="btn p-0 border-0 align-items-center justify-content-center btn-light" type="button">
                            <i class="oi align-self-center" data-icon="arrow_right"></i>
                        </button>
                        <div class="flex-fill ms-1">
                            <div data-embedded-editable="title" data-oe-protected="false" contenteditable="true">
                                <p>Hello World[]stuff</p>
                            </div>
                        </div>
                    </div>
                    <div class="ps-4 ms-1 d-none">
                        <div data-embedded-editable="content" data-oe-protected="false" contenteditable="true">
                            <p>asdf</p>
                        </div>
                    </div>
                </div>
                <p data-selection-placeholder=""><br></p>`)
        );
    });
    test("start of title: should explode toggle", async () => {
        const { editor, el } = await setupEditor(
            unformat(
                `<p><br></p>
                <div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "1" }' contenteditable="false">
                    <div data-embedded-editable="title">
                        <p>[]Hello World</p>
                    </div>
                    <div data-embedded-editable="content">
                        <p>Good</p>
                        <p>Riddance</p>
                    </div>
                </div>
            `
            ),
            {
                config: getConfig([toggleBlockEmbedding]),
            }
        );
        await embeddedToggleMountedPromise.promise;
        deleteBackward(editor);
        expect(getContent(el)).toBe(
            unformat(`
            <p><br></p>
            <p>[]Hello World</p>
            <p>Good</p>
            <p>Riddance</p>
            `)
        );
    });
    test("start of content: should append to title", async () => {
        const { editor } = await setupEditor(
            unformat(`
                <div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "1" }' contenteditable="false">
                    <div data-embedded-editable="title">
                        <p>HelloWorld</p>
                    </div>
                    <div data-embedded-editable="content">
                        <p>[]Good</p>
                        <p>Riddance</p>
                    </div>
                </div>
            `),
            { config: getConfig([toggleBlockEmbedding]) }
        );
        await embeddedToggleMountedPromise.promise;
        deleteBackward(editor);
        expect("[data-embedded-editable='title']").toHaveInnerHTML(`
            <p>HelloWorldGood</p>
        `);
    });
    test("end of content: should unwrap from content", async () => {
        const { editor } = await setupEditor(
            unformat(`
                <div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "1" }' contenteditable="false">
                    <div data-embedded-editable="title">
                        <p>HelloWorld</p>
                    </div>
                    <div data-embedded-editable="content">
                        <p>Good</p>
                        <p>[]Riddance</p>
                    </div>
                </div>
            `),
            { config: getConfig([toggleBlockEmbedding]) }
        );
        await embeddedToggleMountedPromise.promise;
        deleteBackward(editor);
        expect("[data-embedded-editable='content'").toHaveInnerHTML(`
            <p>Good</p>
        `);
        expect(queryOne("[data-embedded='toggleBlock']").nextElementSibling).toHaveOuterHTML(`
            <p>Riddance</p>
        `);
    });
    test("press 'ctrl+a' with leading toggle block should select and delete all content", async () => {
        const { editor, el } = await setupEditor(
            unformat(`
                <div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "1" }' contenteditable="false">
                    <div data-embedded-editable="title">
                        <p>HelloWorld</p>
                    </div>
                    <div data-embedded-editable="content">
                        <p>Good</p>
                        <p>Riddance</p>
                    </div>
                </div>
                <div class="o-paragraph">hello[]</div>
            `),
            { config: getConfig([toggleBlockEmbedding]) }
        );
        await embeddedToggleMountedPromise.promise;
        await press(["CTRL", "A"]); // select all
        deleteBackward(editor);
        expect(getContent(el)).toBe(
            `<p o-we-hint-text='Type "/" for commands' class="o-we-hint">[]<br></p>`
        );
    });
    test("press 'shift+ArrowUp' across multiple adjacent toggle blocks should keep selection in placeholders and delete correctly", async () => {
        const { editor, el } = await setupEditor(
            unformat(`
                <div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "1" }' contenteditable="false">
                    <div data-embedded-editable="title">
                        <p>abc</p>
                    </div>
                    <div data-embedded-editable="content">
                        <p>def</p>
                    </div>
                </div>
                <div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "2" }' contenteditable="false">
                    <div data-embedded-editable="title">
                        <p>ghi</p>
                    </div>
                    <div data-embedded-editable="content">
                        <p>jkl</p>
                    </div>
                </div>
                <div class="o-paragraph">[]mno</div>
            `),
            { config: getConfig([toggleBlockEmbedding]) }
        );
        await embeddedToggleMountedPromise.promise;
        await press(["shift", "arrowup"]);
        expect(getContent(el)).toBe(
            unformat(`
                <p data-selection-placeholder=""><br></p>
                <div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "1" }' contenteditable="false">
                    <div class="d-flex flex-row align-items-center">
                        <button data-available-offline="" aria-label="Toggle block" class="btn p-0 border-0 align-items-center justify-content-center btn-light" type="button">
                            <i class="oi align-self-center" data-icon="arrow_right"></i>
                        </button>
                        <div class="flex-fill ms-1">
                            <div data-embedded-editable="title" data-oe-protected="false" contenteditable="true">
                                <p>abc</p>
                            </div>
                        </div>
                    </div>
                    <div class="ps-4 ms-1 d-none">
                        <div data-embedded-editable="content" data-oe-protected="false" contenteditable="true">
                            <p>def</p>
                        </div>
                    </div>
                </div>
                <p data-selection-placeholder="">]<br></p>
                <div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "2" }' contenteditable="false">
                    <div class="d-flex flex-row align-items-center">
                        <button data-available-offline="" aria-label="Toggle block" class="btn p-0 border-0 align-items-center justify-content-center btn-light" type="button">
                            <i class="oi align-self-center" data-icon="arrow_right"></i>
                        </button>
                        <div class="flex-fill ms-1">
                            <div data-embedded-editable="title" data-oe-protected="false" contenteditable="true">
                                <p>ghi</p>
                            </div>
                        </div>
                    </div>
                    <div class="ps-4 ms-1 d-none">
                        <div data-embedded-editable="content" data-oe-protected="false" contenteditable="true">
                            <p>jkl</p>
                        </div>
                    </div>
                </div>
                <div class="o-paragraph">[mno</div>
            `)
        );
        await press(["shift", "arrowup"]);
        expect(getContent(el)).toBe(
            unformat(`
                <p data-selection-placeholder="">]<br></p>
                <div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "1" }' contenteditable="false">
                    <div class="d-flex flex-row align-items-center">
                        <button data-available-offline="" aria-label="Toggle block" class="btn p-0 border-0 align-items-center justify-content-center btn-light" type="button">
                            <i class="oi align-self-center" data-icon="arrow_right"></i>
                        </button>
                        <div class="flex-fill ms-1">
                            <div data-embedded-editable="title" data-oe-protected="false" contenteditable="true">
                                <p>abc</p>
                            </div>
                        </div>
                    </div>
                    <div class="ps-4 ms-1 d-none">
                        <div data-embedded-editable="content" data-oe-protected="false" contenteditable="true">
                            <p>def</p>
                        </div>
                    </div>
                </div>
                <p data-selection-placeholder=""><br></p>
                <div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "2" }' contenteditable="false">
                    <div class="d-flex flex-row align-items-center">
                        <button data-available-offline="" aria-label="Toggle block" class="btn p-0 border-0 align-items-center justify-content-center btn-light" type="button">
                            <i class="oi align-self-center" data-icon="arrow_right"></i>
                        </button>
                        <div class="flex-fill ms-1">
                            <div data-embedded-editable="title" data-oe-protected="false" contenteditable="true">
                                <p>ghi</p>
                            </div>
                        </div>
                    </div>
                    <div class="ps-4 ms-1 d-none">
                        <div data-embedded-editable="content" data-oe-protected="false" contenteditable="true">
                            <p>jkl</p>
                        </div>
                    </div>
                </div>
                <div class="o-paragraph">[mno</div>
            `)
        );
        deleteBackward(editor);
        expect(getContent(el)).toBe(`<div class="o-paragraph">[]mno</div>`);
    });
});
describe("deleteForward applied to toggle", () => {
    test("empty paragraph, before toggle: should remove empty paragraph", async () => {
        const { editor, el } = await setupEditor(
            unformat(
                `<p>[]<br></p>
                <div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "1" }' contenteditable="false">
                    <div data-embedded-editable="title">
                        <p>HelloWorld</p>
                    </div>
                    <div data-embedded-editable="content">
                        <p>asdf</p>
                    </div>
                </div>
            `
            ),
            {
                config: getConfig([toggleBlockEmbedding]),
            }
        );
        await embeddedToggleMountedPromise.promise;
        deleteForward(editor);
        expect(getContent(el)).toBe(
            unformat(`
                <p data-selection-placeholder=""><br></p>
                <div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "1" }' contenteditable="false">
                    <div class="d-flex flex-row align-items-center">
                        <button data-available-offline="" aria-label="Toggle block" class="btn p-0 border-0 align-items-center justify-content-center btn-light" type="button">
                            <i class="oi align-self-center" data-icon="arrow_right"></i>
                        </button>
                        <div class="flex-fill ms-1">
                            <div data-embedded-editable="title" data-oe-protected="false" contenteditable="true">
                                <p>[]HelloWorld</p>
                            </div>
                        </div>
                    </div>
                    <div class="ps-4 ms-1 d-none">
                        <div data-embedded-editable="content" data-oe-protected="false" contenteditable="true">
                            <p>asdf</p>
                        </div>
                    </div>
                </div>
                <p data-selection-placeholder=""><br></p>`)
        );
    });
    test("end of paragraph, before toggle: should explode sibling toggle", async () => {
        const { editor, el } = await setupEditor(
            unformat(
                `<p>before[]</p>
                <div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "1" }' contenteditable="false">
                    <div data-embedded-editable="title">
                        <p>HelloWorld</p>
                    </div>
                    <div data-embedded-editable="content">
                        <p>asdf</p>
                    </div>
                </div>
            `
            ),
            {
                config: getConfig([toggleBlockEmbedding]),
            }
        );
        await embeddedToggleMountedPromise.promise;
        deleteForward(editor);
        expect(getContent(el)).toBe(
            unformat(`
                <p>before[]HelloWorld</p>
                <p>asdf</p>
            `)
        );
    });
    test("toggle open, end of title: should explode first toggle and append to title", async () => {
        browser.sessionStorage.setItem(`html_editor.ToggleBlock1.showContent`, "true");
        const { editor, el } = await setupEditor(
            unformat(`
                <div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "1" }' contenteditable="false">
                    <div data-embedded-editable="title">
                        <p>HelloWorld[]</p>
                    </div>
                    <div data-embedded-editable="content">
                        <div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "2" }' contenteditable="false">
                            <div data-embedded-editable="title">
                                <p>second</p>
                            </div>
                            <div data-embedded-editable="content">
                                <p>third</p>
                            </div>
                        </div>
                    </div>
                </div>
            `),
            {
                config: getConfig([toggleBlockEmbedding]),
            }
        );
        await embeddedToggleMountedPromise.promise;
        deleteForward(editor);
        expect(getContent(el)).toBe(
            unformat(`
                <p data-selection-placeholder=""><br></p>
                <div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "1" }' contenteditable="false">
                    <div class="d-flex flex-row align-items-center">
                        <button data-available-offline="" aria-label="Toggle block" class="btn p-0 border-0 align-items-center justify-content-center btn-light" type="button">
                            <i class="oi align-self-center" data-icon="arrow_drop_down"></i>
                        </button>
                        <div class="flex-fill ms-1">
                            <div data-embedded-editable="title" data-oe-protected="false" contenteditable="true">
                                <p>HelloWorld[]second</p>
                            </div>
                        </div>
                    </div>
                    <div class="ps-4 ms-1">
                        <div data-embedded-editable="content" data-oe-protected="false" contenteditable="true">
                            <p>third</p>
                        </div>
                    </div>
                </div>
                <p data-selection-placeholder=""><br></p>`)
        );
    });
    test("toggle closed, end of title: should explode sibling toggle and append to title", async () => {
        const { editor, el } = await setupEditor(
            unformat(`
                <div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "1" }' contenteditable="false">
                    <div data-embedded-editable="title">
                        <p>HelloWorld[]</p>
                    </div>
                    <div data-embedded-editable="content">
                        <p>invisible</p>
                    </div>
                </div>
                <div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "2" }' contenteditable="false">
                    <div data-embedded-editable="title">
                        <p>second</p>
                    </div>
                    <div data-embedded-editable="content">
                        <p>third</p>
                    </div>
                </div>
            `),
            {
                config: getConfig([toggleBlockEmbedding]),
            }
        );
        await embeddedToggleMountedPromise.promise;
        deleteForward(editor);
        expect(getContent(el)).toBe(
            unformat(`
                <p data-selection-placeholder=""><br></p>
                <div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "1" }' contenteditable="false">
                    <div class="d-flex flex-row align-items-center">
                        <button data-available-offline="" aria-label="Toggle block" class="btn p-0 border-0 align-items-center justify-content-center btn-light" type="button">
                            <i class="oi align-self-center" data-icon="arrow_right"></i>
                        </button>
                        <div class="flex-fill ms-1">
                            <div data-embedded-editable="title" data-oe-protected="false" contenteditable="true">
                                <p>HelloWorld[]second</p>
                            </div>
                        </div>
                    </div>
                    <div class="ps-4 ms-1 d-none">
                        <div data-embedded-editable="content" data-oe-protected="false" contenteditable="true">
                            <p>invisible</p>
                        </div>
                    </div>
                </div>
                <p>third</p>
            `)
        );
    });
    test("end of content: should explode sibling toggle and append to content", async () => {
        browser.sessionStorage.setItem(`html_editor.ToggleBlock1.showContent`, "true");
        const { editor, el } = await setupEditor(
            unformat(`
                <div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "1" }' contenteditable="false">
                    <div data-embedded-editable="title">
                        <p>HelloWorld</p>
                    </div>
                    <div data-embedded-editable="content">
                        <p>invisible[]</p>
                    </div>
                </div>
                <div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "2" }' contenteditable="false">
                    <div data-embedded-editable="title">
                        <p>second</p>
                    </div>
                    <div data-embedded-editable="content">
                        <p>third</p>
                    </div>
                </div>
            `),
            {
                config: getConfig([toggleBlockEmbedding]),
            }
        );
        await embeddedToggleMountedPromise.promise;
        deleteForward(editor);
        expect(getContent(el)).toBe(
            unformat(`
                <p data-selection-placeholder=""><br></p>
                <div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "1" }' contenteditable="false">
                    <div class="d-flex flex-row align-items-center">
                        <button data-available-offline="" aria-label="Toggle block" class="btn p-0 border-0 align-items-center justify-content-center btn-light" type="button">
                            <i class="oi align-self-center" data-icon="arrow_drop_down"></i>
                        </button>
                        <div class="flex-fill ms-1">
                            <div data-embedded-editable="title" data-oe-protected="false" contenteditable="true">
                                <p>HelloWorld</p>
                            </div>
                        </div>
                    </div>
                    <div class="ps-4 ms-1">
                        <div data-embedded-editable="content" data-oe-protected="false" contenteditable="true">
                            <p>invisible[]second</p>
                        </div>
                    </div>
                </div>
                <p>third</p>
            `)
        );
    });
    test("toggle closed, end of title: should not do anything if sibling node is not available", async () => {
        const { editor, el } = await setupEditor(
            unformat(`
                <div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "1" }' contenteditable="false">
                    <div data-embedded-editable="title">
                        <p>HelloWorld[]</p>
                    </div>
                    <div data-embedded-editable="content">
                        <p>invisible</p>
                    </div>
                </div>
            `),
            {
                config: getConfig([toggleBlockEmbedding]),
            }
        );
        await embeddedToggleMountedPromise.promise;
        deleteForward(editor);
        expect(getContent(el)).toBe(
            unformat(`
                <p data-selection-placeholder=""><br></p>
                <div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "1" }' contenteditable="false">
                    <div class="d-flex flex-row align-items-center">
                        <button data-available-offline="" aria-label="Toggle block" class="btn p-0 border-0 align-items-center justify-content-center btn-light" type="button">
                            <i class="oi align-self-center" data-icon="arrow_right"></i>
                        </button>
                        <div class="flex-fill ms-1">
                            <div data-embedded-editable="title" data-oe-protected="false" contenteditable="true">
                                <p>HelloWorld[]</p>
                            </div>
                        </div>
                    </div>
                    <div class="ps-4 ms-1 d-none">
                        <div data-embedded-editable="content" data-oe-protected="false" contenteditable="true">
                            <p>invisible</p>
                        </div>
                    </div>
                </div>
                <p data-selection-placeholder=""><br></p>
            `)
        );
    });
    test("toggle open, end of title: should append sibling text node content to title", async () => {
        browser.sessionStorage.setItem(`html_editor.ToggleBlock1.showContent`, "true");
        const { editor, el } = await setupEditor(
            unformat(`
                <div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "1" }' contenteditable="false">
                    <div data-embedded-editable="title">
                        <p>HelloWorld[]</p>
                    </div>
                    <div data-embedded-editable="content">
                        test
                        <table><tbody><tr><td>a</td></tr></tbody></table>
                    </div>
                </div>
            `),
            {
                config: getConfig([toggleBlockEmbedding]),
            }
        );
        await embeddedToggleMountedPromise.promise;
        deleteForward(editor);
        expect(getContent(el)).toBe(
            unformat(`
                <p data-selection-placeholder=""><br></p>
                <div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "1" }' contenteditable="false">
                    <div class="d-flex flex-row align-items-center">
                        <button data-available-offline="" aria-label="Toggle block" class="btn p-0 border-0 align-items-center justify-content-center btn-light" type="button">
                            <i class="oi align-self-center" data-icon="arrow_drop_down"></i>
                        </button>
                        <div class="flex-fill ms-1">
                            <div data-embedded-editable="title" data-oe-protected="false" contenteditable="true">
                                <p>HelloWorld[]test</p>
                            </div>
                        </div>
                    </div>
                    <div class="ps-4 ms-1">
                        <div data-embedded-editable="content" data-oe-protected="false" contenteditable="true">
                            <p data-selection-placeholder=""><br></p>
                            <div class="o_table_wrapper"><table><tbody><tr><td>a</td></tr></tbody></table></div>
                            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
                        </div>
                    </div>
                </div>
                <p data-selection-placeholder=""><br></p>
            `)
        );
    });
});
describe("Enter applied to toggle title", () => {
    test("start of title: should create new toggle before", async () => {
        browser.sessionStorage.setItem(`html_editor.ToggleBlock1.showContent`, "true");
        const { editor, el } = await setupEditor(
            unformat(
                `<div data-embedded="toggleBlock" data-oe-protected="true" contenteditable="false" data-embedded-props='{ "toggleBlockId": "1" }'>
                    <div data-embedded-editable="title">
                        <p>[]HelloWorld</p>
                    </div>
                    <div data-embedded-editable="content">
                        <p>asdf</p>
                    </div>
                </div>
            `
            ),
            {
                config: getConfig([toggleBlockEmbedding]),
            }
        );
        await embeddedToggleMountedPromise.promise;
        patchWithCleanup(ToggleBlockPlugin.prototype, {
            getUniqueIdentifier() {
                return "2";
            },
        });
        embeddedToggleMountedPromise = Promise.withResolvers();
        splitBlock(editor);
        await embeddedToggleMountedPromise.promise;
        expect(getContent(el)).toBe(
            unformat(`
                <p data-selection-placeholder=""><br></p>
                <div data-embedded="toggleBlock" data-oe-protected="true" contenteditable="false" data-embedded-props='{"toggleBlockId":"2"}'>
                    <div class="d-flex flex-row align-items-center">
                        <button data-available-offline="" aria-label="Toggle block" class="btn p-0 border-0 align-items-center justify-content-center btn-light" type="button">
                            <i class="oi align-self-center" data-icon="arrow_right"></i>
                        </button>
                        <div class="flex-fill ms-1">
                            <div data-embedded-editable="title" data-oe-protected="false" contenteditable="true">
                                <p><br></p>
                            </div>
                        </div>
                    </div>
                    <div class="ps-4 ms-1 d-none">
                        <div data-embedded-editable="content" data-oe-protected="false" contenteditable="true">
                            <p o-we-hint-text="Add something inside this toggle" class="o-we-hint"><br></p>
                        </div>
                    </div>
                </div>
                <p data-selection-placeholder=""><br></p>
                <div data-embedded="toggleBlock" data-oe-protected="true" contenteditable="false" data-embedded-props='{ "toggleBlockId": "1" }'>
                    <div class="d-flex flex-row align-items-center">
                        <button data-available-offline="" aria-label="Toggle block" class="btn p-0 border-0 align-items-center justify-content-center btn-light" type="button">
                            <i class="oi align-self-center" data-icon="arrow_drop_down"></i>
                        </button>
                        <div class="flex-fill ms-1">
                            <div data-embedded-editable="title" data-oe-protected="false" contenteditable="true">
                                <p>[]HelloWorld</p>
                            </div>
                        </div>
                    </div>
                    <div class="ps-4 ms-1">
                        <div data-embedded-editable="content" data-oe-protected="false" contenteditable="true">
                            <p>asdf</p>
                        </div>
                    </div>
                </div>
                <p data-selection-placeholder=""><br></p>
            `)
        );
    });
    test("toggle closed, non-empty title: should create new sibling toggle with split title", async () => {
        const { editor, el } = await setupEditor(
            unformat(
                `<div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "1" }' contenteditable="false">
                    <div data-embedded-editable="title">
                        <p>Hello []World</p>
                    </div>
                    <div data-embedded-editable="content">
                        <p>asdf</p>
                    </div>
                </div>
            `
            ),
            {
                config: getConfig([toggleBlockEmbedding]),
            }
        );
        await embeddedToggleMountedPromise.promise;
        patchWithCleanup(ToggleBlockPlugin.prototype, {
            getUniqueIdentifier() {
                return "2";
            },
        });
        embeddedToggleMountedPromise = Promise.withResolvers();
        splitBlock(editor);
        await embeddedToggleMountedPromise.promise;
        expect(getContent(el)).toBe(
            unformat(`
            <p data-selection-placeholder=""><br></p>
            <div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "1" }' contenteditable="false">
                <div class="d-flex flex-row align-items-center">
                    <button data-available-offline="" aria-label="Toggle block" class="btn p-0 border-0 align-items-center justify-content-center btn-light" type="button">
                        <i class="oi align-self-center" data-icon="arrow_right"></i>
                    </button>
                    <div class="flex-fill ms-1">
                        <div data-embedded-editable="title" data-oe-protected="false" contenteditable="true">
                            <p>Hello&nbsp;</p>
                        </div>
                    </div>
                </div>
                <div class="ps-4 ms-1 d-none">
                    <div data-embedded-editable="content" data-oe-protected="false" contenteditable="true">
                        <p>asdf</p>
                    </div>
                </div>
            </div>
            <p data-selection-placeholder=""><br></p>
            <div data-embedded="toggleBlock" data-oe-protected="true" contenteditable="false" data-embedded-props='{"toggleBlockId":"2"}'>
                <div class="d-flex flex-row align-items-center">
                    <button data-available-offline="" aria-label="Toggle block" class="btn p-0 border-0 align-items-center justify-content-center btn-light" type="button">
                        <i class="oi align-self-center" data-icon="arrow_right"></i>
                    </button>
                    <div class="flex-fill ms-1">
                        <div data-embedded-editable="title" data-oe-protected="false" contenteditable="true">
                            <p>[]World</p>
                        </div>
                    </div>
                </div>
                <div class="ps-4 ms-1 d-none">
                    <div data-embedded-editable="content" data-oe-protected="false" contenteditable="true">
                        <p o-we-hint-text="Add something inside this toggle" class="o-we-hint"><br></p>
                    </div>
                </div>
            </div>
            <p data-selection-placeholder=""><br></p>
        `)
        );
    });
    test("toggle open, non-empty title: should prepend content with split title", async () => {
        browser.sessionStorage.setItem(`html_editor.ToggleBlock1.showContent`, "true");
        const { editor, el } = await setupEditor(
            unformat(
                `<div data-embedded="toggleBlock" data-oe-protected="true" contenteditable="false" data-embedded-props='{ "toggleBlockId": "1" }'>
                    <div data-embedded-editable="title">
                        <p>Hello []World</p>
                    </div>
                    <div data-embedded-editable="content">
                        <p>asdf</p>
                    </div>
                </div>
            `
            ),
            {
                config: getConfig([toggleBlockEmbedding]),
            }
        );
        await embeddedToggleMountedPromise.promise;
        splitBlock(editor);
        expect(getContent(el)).toBe(
            unformat(`
            <p data-selection-placeholder=""><br></p>
            <div data-embedded="toggleBlock" data-oe-protected="true" contenteditable="false" data-embedded-props='{ "toggleBlockId": "1" }'>
                <div class="d-flex flex-row align-items-center">
                    <button data-available-offline="" aria-label="Toggle block" class="btn p-0 border-0 align-items-center justify-content-center btn-light" type="button">
                        <i class="oi align-self-center" data-icon="arrow_drop_down"></i>
                    </button>
                    <div class="flex-fill ms-1">
                        <div data-embedded-editable="title" data-oe-protected="false" contenteditable="true">
                            <p>Hello&nbsp;</p>
                        </div>
                    </div>
                </div>
                <div class="ps-4 ms-1">
                    <div data-embedded-editable="content" data-oe-protected="false" contenteditable="true">
                        <p>[]World</p>
                        <p>asdf</p>
                    </div>
                </div>
            </div>
            <p data-selection-placeholder=""><br></p>`)
        );
    });
    test("empty title: should explode toggle", async () => {
        browser.sessionStorage.setItem(`html_editor.ToggleBlock1.showContent`, "true");
        const { editor, el } = await setupEditor(
            unformat(
                `<div data-embedded="toggleBlock" data-oe-protected="true" contenteditable="false" data-embedded-props='{ "toggleBlockId": "1" }'>
                    <div data-embedded-editable="title">
                        <p>[]<br></p>
                    </div>
                    <div data-embedded-editable="content">
                        <p>asdf</p>
                    </div>
                </div>
            `
            ),
            {
                config: getConfig([toggleBlockEmbedding]),
            }
        );
        await embeddedToggleMountedPromise.promise;
        splitBlock(editor);
        expect(getContent(el)).toBe(
            unformat(`
                <p o-we-hint-text='Type "/" for commands' class="o-we-hint">[]<br></p>
                <p>asdf</p>
            `)
        );
    });
    test("empty title with inline elements: should explode toggle", async () => {
        browser.sessionStorage.setItem(`html_editor.ToggleBlock1.showContent`, "false");
        const { editor, el } = await setupEditor(
            unformat(
                `<div data-embedded="toggleBlock" data-oe-protected="true" contenteditable="false" data-embedded-props='{ "toggleBlockId": "1" }'>
                    <div data-embedded-editable="title">
                        <p><strong>[]\u200B</strong></p>
                    </div>
                    <div data-embedded-editable="content">
                        <p><br></p>
                    </div>
                </div>
            `
            ),
            {
                config: getConfig([toggleBlockEmbedding]),
            }
        );
        await embeddedToggleMountedPromise.promise;
        splitBlock(editor);
        expect(getContent(el)).toBe(
            unformat(`
                <p o-we-hint-text='Type "/" for commands' class="o-we-hint">[]<br></p>
            `)
        );
    });
    test("empty title with rtl: should preserve direction", async () => {
        browser.sessionStorage.setItem(`html_editor.ToggleBlock1.showContent`, "false");
        const { editor, el } = await setupEditor(
            unformat(
                `<div data-embedded="toggleBlock" data-oe-protected="true" dir="rtl" contenteditable="false" data-embedded-props='{ "toggleBlockId": "1" }'>
                    <div data-embedded-editable="title">
                        <p>[]<br></p>
                    </div>
                    <div data-embedded-editable="content">
                        <p><br></p>
                    </div>
                </div>
            `
            ),
            {
                config: getConfig([toggleBlockEmbedding]),
            }
        );
        await embeddedToggleMountedPromise.promise;
        splitBlock(editor);
        expect(getContent(el)).toBe(
            unformat(`
                <p dir="rtl" o-we-hint-text='Type "/" for commands' class="o-we-hint">[]<br></p>
            `)
        );
    });
});
describe("Tab applied to toggle title", () => {
    test("toggle closed, should move inside previous toggle", async () => {
        browser.sessionStorage.setItem(`html_editor.ToggleBlock1.showContent`, "true");
        const { editor, el } = await setupEditor(
            unformat(
                `<div data-embedded="toggleBlock" data-oe-protected="true" contenteditable="false" data-embedded-props='{ "toggleBlockId": "1" }'>
                    <div data-embedded-editable="title">
                        <p>Goodbye World</p>
                    </div>
                    <div data-embedded-editable="content">
                        <p><br></p>
                    </div>
                </div>
                <div data-embedded="toggleBlock" data-oe-protected="true" contenteditable="false" data-embedded-props='{ "toggleBlockId": "2" }'>
                    <div data-embedded-editable="title">
                        <p>Hello []World</p>
                    </div>
                    <div data-embedded-editable="content">
                        <p>asdf</p>
                    </div>
                </div>
            `
            ),
            {
                config: getConfig([toggleBlockEmbedding]),
            }
        );
        await embeddedToggleMountedPromise.promise;
        await keydownTab(editor);
        await animationFrame();
        expect(getContent(el)).toBe(
            unformat(`
            <p data-selection-placeholder=""><br></p>
            <div data-embedded="toggleBlock" data-oe-protected="true" contenteditable="false" data-embedded-props='{ "toggleBlockId": "1" }'>
                <div class="d-flex flex-row align-items-center">
                    <button data-available-offline="" aria-label="Toggle block" class="btn p-0 border-0 align-items-center justify-content-center btn-light" type="button">
                        <i class="oi align-self-center" data-icon="arrow_drop_down"></i>
                    </button>
                    <div class="flex-fill ms-1">
                        <div data-embedded-editable="title" data-oe-protected="false" contenteditable="true">
                            <p>Goodbye World</p>
                        </div>
                    </div>
                </div>
                <div class="ps-4 ms-1">
                    <div data-embedded-editable="content" data-oe-protected="false" contenteditable="true">
                        <p data-selection-placeholder=""><br></p>
                        <div data-embedded="toggleBlock" data-oe-protected="true" contenteditable="false" data-embedded-props='{ "toggleBlockId": "2" }'>
                            <div class="d-flex flex-row align-items-center">
                                <button data-available-offline="" aria-label="Toggle block" class="btn p-0 border-0 align-items-center justify-content-center btn-light" type="button">
                                    <i class="oi align-self-center" data-icon="arrow_right"></i>
                                </button>
                                <div class="flex-fill ms-1">
                                    <div data-embedded-editable="title" data-oe-protected="false" contenteditable="true">
                                        <p>Hello []World</p>
                                    </div>
                                </div>
                            </div>
                            <div class="ps-4 ms-1 d-none">
                                <div data-embedded-editable="content" data-oe-protected="false" contenteditable="true">
                                    <p>asdf</p>
                                </div>
                            </div>
                        </div>
                        <p data-selection-placeholder=""><br></p>
                    </div>
                </div>
            </div>
            <p data-selection-placeholder=""><br></p>`)
        );
    });
    test("toggle open, should move inside previous toggle and unwrap content", async () => {
        browser.sessionStorage.setItem(`html_editor.ToggleBlock1.showContent`, "true");
        browser.sessionStorage.setItem(`html_editor.ToggleBlock2.showContent`, "true");
        const { editor, el } = await setupEditor(
            unformat(
                `<div data-embedded="toggleBlock" data-oe-protected="true" contenteditable="false" data-embedded-props='{ "toggleBlockId": "1" }'>
                    <div data-embedded-editable="title">
                        <p>Goodbye World</p>
                    </div>
                    <div data-embedded-editable="content">
                        <p><br></p>
                    </div>
                </div>
                <div data-embedded="toggleBlock" data-oe-protected="true" contenteditable="false" data-embedded-props='{ "toggleBlockId": "2" }'>
                    <div data-embedded-editable="title">
                        <p>Hello[]World</p>
                    </div>
                    <div data-embedded-editable="content">
                        <p>asdf</p>
                    </div>
                </div>
            `
            ),
            {
                config: getConfig([toggleBlockEmbedding]),
            }
        );
        await embeddedToggleMountedPromise.promise;
        await keydownTab(editor);
        await animationFrame();
        expect(getContent(el)).toBe(
            unformat(`
            <p data-selection-placeholder=""><br></p>
            <div data-embedded="toggleBlock" data-oe-protected="true" contenteditable="false" data-embedded-props='{ "toggleBlockId": "1" }'>
                <div class="d-flex flex-row align-items-center">
                    <button data-available-offline="" aria-label="Toggle block" class="btn p-0 border-0 align-items-center justify-content-center btn-light" type="button">
                        <i class="oi align-self-center" data-icon="arrow_drop_down"></i>
                    </button>
                    <div class="flex-fill ms-1">
                        <div data-embedded-editable="title" data-oe-protected="false" contenteditable="true">
                            <p>Goodbye World</p>
                        </div>
                    </div>
                </div>
                <div class="ps-4 ms-1">
                    <div data-embedded-editable="content" data-oe-protected="false" contenteditable="true">
                        <p data-selection-placeholder=""><br></p>
                        <div data-embedded="toggleBlock" data-oe-protected="true" contenteditable="false" data-embedded-props='{ "toggleBlockId": "2" }'>
                            <div class="d-flex flex-row align-items-center">
                                <button data-available-offline="" aria-label="Toggle block" class="btn p-0 border-0 align-items-center justify-content-center btn-light" type="button">
                                    <i class="oi align-self-center" data-icon="arrow_drop_down"></i>
                                </button>
                                <div class="flex-fill ms-1">
                                    <div data-embedded-editable="title" data-oe-protected="false" contenteditable="true">
                                        <p>Hello[]World</p>
                                    </div>
                                </div>
                            </div>
                            <div class="ps-4 ms-1">
                                <div data-embedded-editable="content" data-oe-protected="false" contenteditable="true">
                                    <p o-we-hint-text="Add something inside this toggle" class="o-we-hint"><br></p>
                                </div>
                            </div>
                        </div>
                        <p>asdf</p>
                    </div>
                </div>
            </div>
            <p data-selection-placeholder=""><br></p>`)
        );
    });
});
describe("Shift+Tab applied to toggle title", () => {
    test("should become a sibling of parent toggle and append next siblings into own content", async () => {
        browser.sessionStorage.setItem(`html_editor.ToggleBlock1.showContent`, "true");
        const { editor, el } = await setupEditor(
            unformat(
                `<div data-embedded="toggleBlock" data-oe-protected="true" contenteditable="false" data-embedded-props='{ "toggleBlockId": "1" }'>
                    <div data-embedded-editable="title">
                        <p>Goodbye World</p>
                    </div>
                    <div data-embedded-editable="content">
                        <div data-embedded="toggleBlock" data-oe-protected="true" contenteditable="false" data-embedded-props='{ "toggleBlockId": "2" }'>
                            <div data-embedded-editable="title">
                                <p>Old []News</p>
                            </div>
                            <div data-embedded-editable="content">
                                <p><br></p>
                            </div>
                        </div>
                        <p>absorb</p>
                    </div>
                </div>
            `
            ),
            {
                config: getConfig([toggleBlockEmbedding]),
            }
        );
        await embeddedToggleMountedPromise.promise;
        await keydownShiftTab(editor);
        await animationFrame();
        expect(getContent(el)).toBe(
            unformat(`
            <p data-selection-placeholder=""><br></p>
            <div data-embedded="toggleBlock" data-oe-protected="true" contenteditable="false" data-embedded-props='{ "toggleBlockId": "1" }'>
                <div class="d-flex flex-row align-items-center">
                    <button data-available-offline="" aria-label="Toggle block" class="btn p-0 border-0 align-items-center justify-content-center btn-light" type="button">
                        <i class="oi align-self-center" data-icon="arrow_drop_down"></i>
                    </button>
                    <div class="flex-fill ms-1">
                        <div data-embedded-editable="title" data-oe-protected="false" contenteditable="true">
                            <p>Goodbye World</p>
                        </div>
                    </div>
                </div>
                <div class="ps-4 ms-1">
                    <div data-embedded-editable="content" data-oe-protected="false" contenteditable="true">
                        <p o-we-hint-text="Add something inside this toggle" class="o-we-hint"><br></p>
                    </div>
                </div>
            </div>
            <p data-selection-placeholder=""><br></p>
            <div data-embedded="toggleBlock" data-oe-protected="true" contenteditable="false" data-embedded-props='{ "toggleBlockId": "2" }'>
                <div class="d-flex flex-row align-items-center">
                    <button data-available-offline="" aria-label="Toggle block" class="btn p-0 border-0 align-items-center justify-content-center btn-light" type="button">
                        <i class="oi align-self-center" data-icon="arrow_drop_down"></i>
                    </button>
                    <div class="flex-fill ms-1">
                        <div data-embedded-editable="title" data-oe-protected="false" contenteditable="true">
                            <p>Old []News</p>
                        </div>
                    </div>
                </div>
                <div class="ps-4 ms-1">
                    <div data-embedded-editable="content" data-oe-protected="false" contenteditable="true">
                        <p>absorb</p>
                    </div>
                </div>
            </div>
            <p data-selection-placeholder=""><br></p>
        `)
        );
    });
});
describe("Hide and show toggle content", () => {
    test("Change toggle state", async () => {
        await setupEditor(
            unformat(
                `<div data-embedded="toggleBlock" data-oe-protected="true" contenteditable="false" data-embedded-props='{ "toggleBlockId": "1" }'>
                    <div data-embedded-editable="title">
                        <p>Hello []World</p>
                    </div>
                    <div data-embedded-editable="content">
                        <p>asdf</p>
                    </div>
                </div>
            `
            ),
            {
                config: getConfig([toggleBlockEmbedding]),
            }
        );
        await embeddedToggleMountedPromise.promise;
        expect(
            queryOne("[data-embedded-editable='content']").parentElement.matches(".d-none")
        ).toBe(true);
        await contains("[data-embedded='toggleBlock'] button").click();
        await animationFrame();
        expect(
            queryOne("[data-embedded-editable='content']").parentElement.matches(".d-none")
        ).toBe(false);
    });
    test.tags("desktop");
    test("Changing toggle state should update power buttons position", async () => {
        const { el } = await setupEditor(
            unformat(
                `<div data-embedded="toggleBlock" data-oe-protected="true" contenteditable="false" data-embedded-props='{ "toggleBlockId": "1" }'>
                    <div data-embedded-editable="title">
                        <p>Hello World</p>
                    </div>
                    <div data-embedded-editable="content">
                        <p>asdf</p>
                    </div>
                </div>
                <p>[]<br></p>
            `
            ),
            {
                config: getConfig([toggleBlockEmbedding]),
            }
        );
        el.style.minHeight = "600px";
        const powerButtons = queryOne(".o_we_power_buttons");
        const p = el.lastChild;
        await embeddedToggleMountedPromise.promise;
        expect(
            queryOne("[data-embedded-editable='content']").parentElement.matches(".d-none")
        ).toBe(true);
        await contains("[data-embedded='toggleBlock'] button").click();
        await animationFrame();
        expect(
            queryOne("[data-embedded-editable='content']").parentElement.matches(".d-none")
        ).toBe(false);
        let pRect = p.getBoundingClientRect();
        let powerButtonsRect = powerButtons.getBoundingClientRect();
        expect(pRect.top).toEqual(powerButtonsRect.top);
        await contains("[data-embedded='toggleBlock'] button").click();
        await animationFrame();
        expect(
            queryOne("[data-embedded-editable='content']").parentElement.matches(".d-none")
        ).toBe(true);
        pRect = p.getBoundingClientRect();
        powerButtonsRect = powerButtons.getBoundingClientRect();
        expect(pRect.top).toEqual(powerButtonsRect.top);
    });
});
describe("Insert (paste, drop) inside toggle title", () => {
    test("Only allow one paragraph related element inside title", async () => {
        const { editor, el } = await setupEditor(
            unformat(
                `<div data-embedded="toggleBlock" data-oe-protected="true" contenteditable="false" data-embedded-props='{ "toggleBlockId": "1" }'>
                    <div data-embedded-editable="title">
                        <div class="o-paragraph">Hello[]World</div>
                    </div>
                    <div data-embedded-editable="content">
                        <p>asdf</p>
                    </div>
                </div>
            `
            ),
            {
                config: getConfig([toggleBlockEmbedding]),
            }
        );
        await embeddedToggleMountedPromise.promise;
        expect("[data-embedded-editable='title']").toHaveInnerHTML(`
            <div class="o-paragraph">HelloWorld</div>
        `);
        editor.shared.dom.insert(parseHTML(editor.document, `<p>New</p>`));
        commit(editor);
        expect("[data-embedded-editable='title']").toHaveInnerHTML(`
            <div class="o-paragraph">HelloNewWorld</div>
        `);
        editor.shared.dom.insert(
            parseHTML(editor.document, `<div class="oe_unbreakable">brol</div>`)
        );
        commit(editor);
        expect(getContent(el)).toBe(
            unformat(`
                <p data-selection-placeholder=""><br></p>
                <div data-embedded="toggleBlock" data-oe-protected="true" contenteditable="false" data-embedded-props='{ "toggleBlockId": "1" }'>
                    <div class="d-flex flex-row align-items-center">
                        <button data-available-offline="" aria-label="Toggle block" class="btn p-0 border-0 align-items-center justify-content-center btn-light" type="button"><i class="oi align-self-center" data-icon="arrow_right"></i></button>
                        <div class="flex-fill ms-1">
                            <div data-embedded-editable="title" data-oe-protected="false" contenteditable="true">
                                <div class="o-paragraph">HelloNew</div>
                            </div>
                        </div>
                    </div>
                    <div class="ps-4 ms-1 d-none">
                        <div data-embedded-editable="content" data-oe-protected="false" contenteditable="true">
                            <p>asdf</p>
                        </div>
                    </div>
                </div>
                <p data-selection-placeholder=""><br></p>
                <div class="oe_unbreakable">brol</div>
                <div class="o-paragraph">[]World</div>
            `)
        );
    });
});

describe("hint", () => {
    test("should show normal hint when focusing embedded content element", async () => {
        const { el } = await setupEditor(
            unformat(`<div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "1" }' contenteditable="false">
                    <div data-embedded-editable="title">
                        <p>[]<br></p>
                    </div>
                    <div data-embedded-editable="content">
                        <p><br></p>
                    </div>
                </div>`),
            {
                config: getConfig([toggleBlockEmbedding]),
            }
        );
        await embeddedToggleMountedPromise.promise;
        expect("[data-embedded-editable='title']").toHaveInnerHTML(
            '<p o-we-hint-text="Toggle title" class="o-we-hint"><br></p>'
        );
        await contains("[data-embedded='toggleBlock'] button").click();
        await animationFrame();
        const content = el.querySelector("[data-embedded-editable='content'");
        expect(content).toHaveInnerHTML(
            '<p o-we-hint-text="Add something inside this toggle" class="o-we-hint"><br></p>'
        );
        setContent(content, "<p>[]<br></p>");
        await tick(); // selectionChange
        expect(content).toHaveInnerHTML(
            `<p o-we-hint-text='Type "/" for commands' class="o-we-hint"><br></p>`
        );
    });
});

describe("Toggle block: Switch Direction", () => {
    test("should properly switch the direction of the toggle block (rtl)", async () => {
        const { editor, el } = await setupEditor(
            unformat(
                `
                <div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "1" }' contenteditable="false">
                    <div data-embedded-editable="title">
                        <p>HelloWorld[]</p>
                    </div>
                    <div data-embedded-editable="content">
                        <p>asdf</p>
                    </div>
                </div>
            `
            ),
            {
                config: getConfig([toggleBlockEmbedding]),
            }
        );
        await embeddedToggleMountedPromise.promise;
        switchDirection(editor);
        expect(getContent(el)).toBe(
            unformat(
                `
                <p data-selection-placeholder=""><br></p>
                <div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "1" }' contenteditable="false" dir="rtl">
                    <div class="d-flex flex-row align-items-center">
                        <button data-available-offline="" aria-label="Toggle block" class="btn p-0 border-0 align-items-center justify-content-center btn-light" type="button">
                            <i class="oi align-self-center" data-icon="arrow_right"></i>
                        </button>
                        <div class="flex-fill ms-1">
                            <div data-embedded-editable="title" data-oe-protected="false" contenteditable="true">
                                <p>HelloWorld[]</p>
                            </div>
                        </div>
                    </div>
                    <div class="ps-4 ms-1 d-none">
                        <div data-embedded-editable="content" data-oe-protected="false" contenteditable="true">
                            <p>asdf</p>
                        </div>
                    </div>
                </div>
                <p data-selection-placeholder=""><br></p>
            `
            )
        );
    });
    test("should insert a new sibling toggle block with RTL direction on Enter", async () => {
        const { editor, el } = await setupEditor(
            unformat(
                `<div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "1" }' contenteditable="false" dir="rtl">
                    <div data-embedded-editable="title">
                        <p>HelloWorld[]</p>
                    </div>
                    <div data-embedded-editable="content">
                        <p>asdf</p>
                    </div>
                </div>
            `
            ),
            {
                config: getConfig([toggleBlockEmbedding]),
            }
        );
        patchWithCleanup(ToggleBlockPlugin.prototype, {
            getUniqueIdentifier() {
                return "2";
            },
        });
        embeddedToggleMountedPromise = Promise.withResolvers();
        splitBlock(editor);
        await embeddedToggleMountedPromise.promise;
        expect(getContent(el)).toBe(
            unformat(
                `
                <p data-selection-placeholder=""><br></p>
                <div data-embedded="toggleBlock" data-oe-protected="true" data-embedded-props='{ "toggleBlockId": "1" }' contenteditable="false" dir="rtl">
                    <div class="d-flex flex-row align-items-center">
                        <button data-available-offline="" aria-label="Toggle block" class="btn p-0 border-0 align-items-center justify-content-center btn-light" type="button">
                            <i class="oi align-self-center" data-icon="arrow_right"></i>
                        </button>
                        <div class="flex-fill ms-1">
                            <div data-embedded-editable="title" data-oe-protected="false" contenteditable="true">
                                <p>HelloWorld</p>
                            </div>
                        </div>
                    </div>
                    <div class="ps-4 ms-1 d-none">
                        <div data-embedded-editable="content" data-oe-protected="false" contenteditable="true">
                            <p>asdf</p>
                        </div>
                    </div>
                </div>
                <p data-selection-placeholder=""><br></p>
                <div data-embedded="toggleBlock" data-oe-protected="true" contenteditable="false" data-embedded-props='{"toggleBlockId":"2"}' dir="rtl">
                    <div class="d-flex flex-row align-items-center">
                        <button data-available-offline="" aria-label="Toggle block" class="btn p-0 border-0 align-items-center justify-content-center btn-light" type="button">
                            <i class="oi align-self-center" data-icon="arrow_right"></i>
                        </button>
                        <div class="flex-fill ms-1">
                            <div data-embedded-editable="title" data-oe-protected="false" contenteditable="true">
                                <p o-we-hint-text="Toggle title" class="o-we-hint">[]<br></p>
                            </div>
                        </div>
                    </div>
                    <div class="ps-4 ms-1 d-none">
                        <div data-embedded-editable="content" data-oe-protected="false" contenteditable="true">
                            <p o-we-hint-text="Add something inside this toggle" class="o-we-hint"><br></p>
                        </div>
                    </div>
                </div>
                <p data-selection-placeholder=""><br></p>
            `
            )
        );
    });
});

describe("create with powerbox", () => {
    test("current line text should be used when creating new toggle block", async () => {
        const { editor } = await setupEditor(`<p>ab[]c</p>`, {
            config: getConfig([toggleBlockEmbedding]),
        });
        await insertText(editor, "/toggle");
        await press("Enter");
        expect(
            "[data-embedded='toggleBlock'] [data-embedded-editable='title']:contains('abc')"
        ).toHaveCount(1);
    });
    test("title element should be same as current block if current block is heading", async () => {
        const { editor } = await setupEditor(`<h1><font style="color: #ff0000">abc[]</font></h1>`, {
            config: getConfig([toggleBlockEmbedding]),
        });
        await insertText(editor, "/toggle");
        await waitFor(".o-we-powerbox");
        await press("Enter");
        expect("[data-embedded='toggleBlock'] [data-embedded-editable='title']").toHaveInnerHTML(
            `<h1><font style="color: #ff0000">abc</font></h1>`
        );
    });
});
