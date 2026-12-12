import { EmbeddedComponentPlugin } from "@html_editor/others/embedded_component_plugin";
import { invalidateCache } from "@html_editor/utils/image_processing";
import { fixInvalidHTML } from "@html_editor/utils/sanitize";
import { Wysiwyg } from "@html_editor/wysiwyg";
import { afterEach, animationFrame, expect, getFixture, queryOne, tick } from "@odoo/hoot";
import { Component, markup, onWillDestroy, t, useApp, useProps, xml } from "@odoo/owl";
import { toExplicitString } from "@web/../lib/hoot/hoot_utils";
import { destroyApp, isSmall, mountWithCleanup } from "@web/../tests/web_test_helpers";
import { processThroughCleanForSave } from "./dispatch";
import { getContent, getSelection, setContent, setSelection } from "./selection";
import { MAIN_PLUGINS } from "@html_editor/plugin_sets";

export const Direction = {
    BACKWARD: "BACKWARD",
    FORWARD: "FORWARD",
};

const defaultTestConfig = {
    debouncePowerbuttons: false,
    debounceHints: false,
};

export const PLUGINS_TO_EXCLUDE = ["contrast"];
export const TEST_PLUGINS = MAIN_PLUGINS.filter((p) => !PLUGINS_TO_EXCLUDE.includes(p.id));

// Cached object URLs are revoked after each test
afterEach(invalidateCache);

// A generic base64 image for testing
export const base64Img =
    "data:image/png;base64, iVBORw0KGgoAAAANSUhEUgAAAAUA\n        AAAFCAYAAACNbyblAAAAHElEQVQI12P4//8/w38GIAXDIBKE0DHxgljNBAAO\n            9TXL0Y4OHwAAAABJRU5ErkJggg==";

class TestEditor extends Component {
    static template = xml`
        <t t-if="this.props.styleContent">
            <style t-out="this.props.styleContent"></style>
        </t>
        <Wysiwyg t-props="this.wysiwygProps" />`;
    static components = { Wysiwyg };
    props = useProps({
        wysiwygProps: t.any(),
        content: t.any(),
        styleContent: t.any().optional(),
        onMounted: t.any().optional(),
        onWillDestroy: t.any().optional(),
    });

    app = useApp();

    setup() {
        const props = this.props;
        const content = fixInvalidHTML(props.content);
        this.wysiwygProps = Object.assign({}, this.props.wysiwygProps);
        const iframe = this.props.wysiwygProps.iframe;
        const oldOnLoad = this.wysiwygProps.onLoad;
        this.wysiwygProps.onLoad = function (editor) {
            const oldAttach = editor.attachTo;
            editor.attachTo = function (el) {
                // @todo @phoenix move it to setupMultiEditor
                if (iframe) {
                    // el is here the body
                    var html = `<div>${content || ""}</div><style>${props.styleContent}</style>`;
                    el.innerHTML = html;
                    el = el.firstChild;
                }
                if (content) {
                    el.setAttribute("contenteditable", true); // so we can focus it if needed
                    const configSelection = getSelection(el, content);
                    if (configSelection) {
                        el.focus();
                    }
                    if (props.onMounted) {
                        props.onMounted(el);
                    } else {
                        setContent(el, content);
                    }
                }
                oldAttach.call(this, el);
            };
            oldOnLoad.call(this, editor);
        };
        if (this.props.onWillDestroy) {
            onWillDestroy(this.props.onWillDestroy);
        }
        if (this.wysiwygProps.config.Plugins?.includes(EmbeddedComponentPlugin)) {
            this.wysiwygProps.config.embeddedComponentInfo = {
                app: this.app,
                env: this.env,
            };
        }
    }
}

/**
 * @typedef { Object } TestConfig
 * @property { import("@html_editor/editor").EditorConfig } [config]
 * @property { string } [styleContent]
 * @property { Function } [onMounted]
 * @property { Object } [props]
 * @property { boolean } [toolbar]
 * @property { Object } [env]
 * @property { HTMLElement } [target] element in which to mount the editor
 */

/**
 * @typedef { import("@html_editor/plugin").Plugin } Plugin
 * @typedef { import("@html_editor/plugin").Editor } Editor
 */

/**
 * @param { string } content
 * @param {TestConfig} [options]
 * @returns { Promise<{el: HTMLElement; editor: Editor; plugins: Map<string,Plugin>}> }
 */
export async function setupEditor(content, options = {}) {
    // A previous test may have left the focus in a removed iframe: the main
    // document would then not get it back when focusing one of its elements.
    if (!document.hasFocus()) {
        window.focus();
    }
    const wysiwygProps = Object.assign({}, options.props);
    options.config ??= {};

    // Plugin assembly logic:
    const basePlugins = options.config.basePlugins ?? TEST_PLUGINS;
    const includePlugins = options.config.includePlugins ?? [];
    const excludePlugins = options.config.excludePlugins ?? [];

    options.config.Plugins = [...new Set([...basePlugins, ...includePlugins])].filter(
        (p) => !excludePlugins.includes(p)
    );

    wysiwygProps.config = {
        ...defaultTestConfig,
        ...(options.config || {}),
    };
    const attachedEditor = new Promise((resolve) => {
        wysiwygProps.onLoad = (editor) => {
            const oldAttachTo = editor.attachTo;
            editor.attachTo = function (el) {
                oldAttachTo.call(this, el);
                resolve(editor);
            };
        };
    });
    const styleContent = options.styleContent || "";
    const editorComponent = await mountWithCleanup(TestEditor, {
        target: options.target,
        props: {
            // TODO: Move the markup call up the chain and call markup at source.
            // markup: Not the correct place to call markup as content can be anything but would be okay for the tests.
            content: markup(content),
            wysiwygProps,
            styleContent,
            onMounted: options.onMounted,
            onWillDestroy: options.onWillDestroy,
        },
    });

    // awaiting for mountWithCleanup is not enough when mounted in an iframe,
    // @see Wysiwyg.onMounted
    const editor = await attachedEditor;
    const plugins = new Map(editor.plugins.map((plugin) => [plugin.constructor.id, plugin]));
    if (plugins.get("embeddedComponents")) {
        // await an extra animation frame for embedded components mounting
        // TODO @phoenix: would be more accurate to register mounting
        // promises in embedded_component_plugin and await them, change this
        // if there is an issue.
        await animationFrame();
    }

    // @todo: return editor, tests can destructure const { editable } = ... if they want
    return {
        el: editor.editable,
        editor,
        plugins,
        editorComponent,
    };
}

export function reverseTextualSelection(content) {
    return content.replace("[", "°°°").replace("]", "[").replace("°°°", "]").replace("][", "[]");
}

/**
 * @typedef { Object } StepFunctionHelpers
 * @property { (string) => void } assertContentEquals
 * @property { ({ anchorNode: Node, anchorOffset: Number, focusNode?: Node, focusOffset?: Number }) => void } setTestSelection
 */
/**
 * @typedef { Object } TestEditorConfig
 * @property { string } contentBefore
 * @property { string } [contentBeforeEdit]
 * @property { (editor: Editor, helpers: StepFunctionHelpers) => Promise<void> } [stepFunction]
 * @property { string } [contentAfter]
 * @property { string } [contentAfterEdit]
 * @property { (content: string, expected: string, phase: string, editor: Editor) => Promise<void> } [compareFunction]
 * @property { boolean } [testInBothDirections = true] set to false to disable automatic reverse selection testing
 * @property { string } [reverseSelection = false] set to true to reverse the selection at every step
 */

/**
 * TODO maybe we should add "styleContent" or use setupEditor directly
 * @param {TestEditorConfig & TestConfig} config
 */
export async function testEditor(config) {
    let {
        contentBefore,
        contentBeforeEdit,
        stepFunction,
        contentAfter,
        contentAfterEdit,
        compareFunction,
        // Selection direction handling doesn't depend on screen size: covered
        // by large screen tests
        testInBothDirections = !isSmall(),
        reverseSelection = false,
    } = config;
    if (!compareFunction) {
        compareFunction = (content, expected, phase) => {
            expect(content).toBe(expected, {
                message: `(testEditor) ${
                    phase + (reverseSelection ? " (reversed selection)" : "")
                } should be strictly equal to ${toExplicitString(expected)}`,
            });
        };
    }
    delete config.props?.mobile;
    const willBeDestroyed = Promise.withResolvers();
    config.onWillDestroy = () => willBeDestroyed.resolve();
    const { el, editor } = await setupEditor(
        reverseSelection ? reverseTextualSelection(contentBefore) : contentBefore,
        config
    );
    // The stageSelection should have been triggered by the click on
    // the editable. As we set the selection programmatically, we dispatch the
    // selection here for the commands that relies on it.
    // If the selection of the editor would be programatically set upon start
    // (like an autofocus feature), it would be the role of the autofocus
    // feature to trigger the stageSelection.
    editor.shared.selection.stageSelection();

    if (config.props?.iframe) {
        expect(".o-wysiwyg iframe").toHaveCount(1);
    }

    // Wait for selectionchange handlers to react before any actual testing.
    await tick();

    if (contentBeforeEdit) {
        // we should do something before (sanitize)
        await compareFunction(
            getContent(el, config.options),
            reverseSelection ? reverseTextualSelection(contentBeforeEdit) : contentBeforeEdit,
            "Editor content, before edit",
            editor
        );
    }

    if (stepFunction) {
        await stepFunction(editor, {
            assertContentEquals: (expectedContent) => {
                expect(getContent(el, config.options)).toBe(
                    reverseSelection ? reverseTextualSelection(expectedContent) : expectedContent
                );
            },
            setTestSelection: ({
                anchorNode,
                anchorOffset,
                focusNode = anchorNode,
                focusOffset = anchorOffset,
            }) => {
                setSelection({
                    anchorNode: reverseSelection ? focusNode : anchorNode,
                    anchorOffset: reverseSelection ? focusOffset : anchorOffset,
                    focusNode: reverseSelection ? anchorNode : focusNode,
                    focusOffset: reverseSelection ? anchorOffset : focusOffset,
                });
            },
        });
    }

    if (contentAfterEdit) {
        await compareFunction(
            getContent(el, config.options),
            reverseSelection ? reverseTextualSelection(contentAfterEdit) : contentAfterEdit,
            "Editor content, after edit",
            editor
        );
    }
    if (contentAfter) {
        // Test the saved value, with added cursor markers for convenience of testing.
        const content = editor.getContent(); // Saved value.
        processThroughCleanForSave(editor, el, { preserveSelection: true });
        const innerHTML = el.innerHTML; // Cleaned value without cursors.
        await compareFunction(
            getContent(el, config.options),
            reverseSelection ? reverseTextualSelection(contentAfter) : contentAfter,
            "Editor content, after clean",
            editor
        );
        // Test that the saved value matches the cleaned value tested above.
        await compareFunction(content, innerHTML, "Value from editor.getContent()", editor);
    }
    destroyApp();
    await willBeDestroyed.promise;

    if (
        testInBothDirections &&
        [contentBeforeEdit, contentBefore].some((c) => c?.includes("[") && !c?.includes("[]"))
    ) {
        // The test includes a non-collapsed selection -> test it in both
        // directions.
        config.testInBothDirections = false;
        config.reverseSelection = true;
        await testEditor(config);
    }
}
/**
 * @todo: remove this?
 *
 * @param {Object} props
 * @returns { Promise<{el: HTMLElement, wysiwyg: Wysiwyg}> } result
 */
export async function setupWysiwyg(props = {}) {
    const content = props.content;
    delete props.content;
    const wysiwyg = await mountWithCleanup(Wysiwyg, { props });
    const el = /** @type {HTMLElement} **/ (
        queryOne(`${props.iframe ? ":iframe " : ""}.odoo-editor-editable`)
    );
    if (content) {
        // force selection to be put properly
        setContent(el, content);
    }
    return { wysiwyg, el };
}

export function insertTestHtml(innerHtml) {
    const container = getFixture();
    container.classList.add("odoo-editor-editable");
    container.setAttribute("contenteditable", "true");
    container.innerHTML = innerHtml;
    return container.childNodes;
}
