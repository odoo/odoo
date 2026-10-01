import { Plugin } from "@html_editor/plugin";
import { closestElement } from "@html_editor/utils/dom_traversal";
import { registry } from "@web/core/registry";

export class CompareImageOptionPlugin extends Plugin {
    static id = "compareImageOption";
    /** @type {import("plugins").WebsiteResources} */
    resources = {
        so_content_addition_selectors: [".s_compare_image"],
        replace_media_dialog_params_processors: (params) => {
            if (params.node.matches(".s_compare_image_frame img")) {
                params.onlyImages = true;
            }
            return params;
        },
        properties: {
            predicate: (node) => closestElement(node, ".s_compare_image_label"),
            powerbox: false,
        },
    };
}

registry.category("website-plugins").add(CompareImageOptionPlugin.id, CompareImageOptionPlugin);
