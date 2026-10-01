import { Plugin } from "@html_editor/plugin";
import { closestElement } from "@html_editor/utils/dom_traversal";
import { registry } from "@web/core/registry";

export class CompareImageOptionPlugin extends Plugin {
    static id = "compareImageOption";
    static dependencies = ["selection"];
    /** @type {import("plugins").WebsiteResources} */
    resources = {
        so_content_addition_selectors: [".s_compare_image"],
        replace_media_dialog_params_processors: (params) => {
            if (params.node.matches(".s_compare_image_frame img")) {
                params.onlyImages = true;
            }
            return params;
        },
        formattable_node_providers: this.getBadgeToResize.bind(this),
    };

    /**
     * Resizes the badge itself when its whole text is selected, as a smaller
     * font size on the text alone leaves an empty space above it.
     */
    getBadgeToResize(node, { formatSpec }) {
        const badgeEl = closestElement(node, ".s_compare_image_badge");
        if (
            badgeEl &&
            formatSpec.id === "fontSize" &&
            this.dependencies.selection.areNodeContentsFullySelected(badgeEl)
        ) {
            return badgeEl;
        }
    }
}

registry.category("website-plugins").add(CompareImageOptionPlugin.id, CompareImageOptionPlugin);
