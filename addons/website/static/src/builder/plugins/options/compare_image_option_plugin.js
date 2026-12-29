import { Plugin } from "@html_editor/plugin";
import { closestElement, selectElements } from "@html_editor/utils/dom_traversal";
import { registry } from "@web/core/registry";

const TRANSFORMING_CLASS = "o_compare_image_transforming";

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
        system_classes: [TRANSFORMING_CLASS],
        clean_for_save_processors: (rootEl) => {
            for (const imageEl of selectElements(rootEl, `.${TRANSFORMING_CLASS}`)) {
                imageEl.classList.remove(TRANSFORMING_CLASS);
            }
            return rootEl;
        },
    };

    setup() {
        this.onMainComponentsUpdate = this.onMainComponentsUpdate.bind(this);
        registry
            .category("main_components")
            .addEventListener("UPDATE", this.onMainComponentsUpdate);
    }

    destroy() {
        super.destroy();
        registry
            .category("main_components")
            .removeEventListener("UPDATE", this.onMainComponentsUpdate);
    }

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

    /**
     * Marks the image being transformed, so that the edit mode shows the whole
     * image instead of its side of the divider, as the crop tool does.
     */
    onMainComponentsUpdate({ detail: { key, operation, value } }) {
        if (key !== "ImageTransformation") {
            return;
        }
        this.transformedImageEl?.classList.remove(TRANSFORMING_CLASS);
        this.transformedImageEl = null;
        if (operation === "add" && value.props.image.matches(".s_compare_image_frame img")) {
            this.transformedImageEl = value.props.image;
            this.transformedImageEl.classList.add(TRANSFORMING_CLASS);
        }
    }
}

registry.category("website-plugins").add(CompareImageOptionPlugin.id, CompareImageOptionPlugin);
