import { Plugin } from "@html_editor/plugin";
import { registry } from "@web/core/registry";

export class MassMailingImageSnippetOptionPlugin extends Plugin {
    static id = "mass_mailing.imageSnippetOption";
    static dependencies = ["imageSnippetOption"];
    resources = {
        on_snippet_dropped_handlers: this.onSnippetDropped.bind(this),
        removable_in_not_editable_selectors: [
            "img.o_editable_media",
            // Let the emptied link be cleaned up with its wrapper after removing the logo.
            ".o_not_editable > a:empty",
        ],
    };

    async onSnippetDropped({ snippetEl, dragState }) {
        if (!snippetEl.matches("p:has(> .s_image)")) {
            return;
        }
        const imageEl = snippetEl.querySelector(".s_image");
        return this.dependencies.imageSnippetOption.onSnippetDropped({
            snippetEl: imageEl,
            dragState,
        });
    }
}

registry
    .category("mass_mailing-builder-plugins")
    .add(MassMailingImageSnippetOptionPlugin.id, MassMailingImageSnippetOptionPlugin);
