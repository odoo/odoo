import { Plugin } from "@html_editor/plugin";
import { isProtected } from "@html_editor/utils/dom_info";
import { selectElements } from "@html_editor/utils/dom_traversal";
import { withSequence } from "@html_editor/utils/resource";

export class LegacyCompatibilityPlugin extends Plugin {
    static id = "legacyCompatibility";
    static dependencies = ["dom", "selection"];
    /** @type {import("plugins").EditorResources} */
    resources = {
        // Before the other processors, so that they only see spans.
        normalize_processors: withSequence(0, this.replaceFontsToSpans.bind(this)),
    };

    setup() {
        this.renameLastHistorySteps();
    }

    /**
     * Rename all `data-last-history-steps` attributes to
     * `data-last-history-commits` to ensure compatibility with the old naming.
     */
    renameLastHistorySteps() {
        const OLD_NAME = "data-last-history-steps";
        const NEW_NAME = "data-last-history-commits";
        for (const element of selectElements(this.editable, `[${OLD_NAME}]`)) {
            element.setAttribute(NEW_NAME, element.getAttribute(OLD_NAME));
            element.removeAttribute(OLD_NAME);
        }
    }

    /**
     * Replace `<font>` elements with `<span>` elements. The editor no longer
     * produces them, but they can still come from older content, templates or
     * pasted html.
     *
     * @param {HTMLElement} root
     * @returns {HTMLElement}
     */
    replaceFontsToSpans(root) {
        // Protected content is left untouched by the editor.
        const fonts = selectElements(root, "font").filter((font) => !isProtected(font));
        if (!fonts.length) {
            return root;
        }
        const cursors = this.dependencies.selection.preserveSelection();
        for (const font of fonts) {
            const span = this.dependencies.dom.setTagName(font, "span");
            cursors.remapNode(font, span);
            if (font === root) {
                root = span;
            }
        }
        cursors.restore();
        return root;
    }
}
