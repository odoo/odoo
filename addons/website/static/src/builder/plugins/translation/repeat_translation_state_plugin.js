import { Plugin } from "@html_editor/plugin";
import { selectElements } from "@html_editor/utils/dom_traversal";
import { withSequence } from "@html_editor/utils/resource";
import { unwrapContents } from "@html_editor/utils/dom";
import { registry } from "@web/core/registry";

/**
 * @typedef {import("plugins").CSSSelector[]} force_background_translation_state_selectors
 * elements that may be inside a translation span and have a background-color
 * hiding the span's color showing the translation state
 */

class RepeatTranslationStatePlugin extends Plugin {
    static id = "translateStateInButton";
    static dependencies = ["selection"];

    /** @type {import("plugins").WebsiteResources} */
    resources = {
<<<<<<< 84bd9e14255d98849fdcf2f29ddf2e5c0a4eace7
        force_background_translation_state_selectors: [
            ".alert > .o_file_name_container",
            "span.d-block",
        ],
||||||| 276a7ea56d44e4195bd5500c730a96d55058697f
        force_background_translation_state_selectors: ".alert > .o_file_name_container",
=======
        force_background_translation_state_selectors: ".alert > .o_file_name_container > a",
>>>>>>> cf963fafce39ef01fdfa92ed09412339ccdc5566
        // lower sequence than the default to run before FeffPlugin's handler
        normalize_processors: withSequence(5, (root) => {
            const cursors = this.dependencies.selection.preserveSelection();
            for (const el of root.querySelectorAll(".o_translation_state_inner_span")) {
                unwrapContents(el);
            }
            for (const el of selectElements(
                root,
                `[data-oe-translation-state] :is(${this.getResource(
                    "force_background_translation_state_selectors"
                ).join(",")})`
            )) {
                // wrap content in span.o_translation_state_inner_span
                const repeater = this.document.createElement("span");
                repeater.classList.add("o_translation_state_inner_span");
                repeater.replaceChildren(...el.childNodes);
                el.replaceChildren(repeater);
            }
            cursors.restore();
            return root;
        }),
        clean_for_save_processors: (root) => {
            for (const el of selectElements(root, ".o_translation_state_inner_span")) {
                unwrapContents(el);
            }
            return root;
        },
    };
}

registry
    .category("translation-plugins")
    .add(RepeatTranslationStatePlugin.id, RepeatTranslationStatePlugin);
