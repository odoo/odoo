import { getMimetypeBeforeShape } from "@html_builder/utils/image";
import { isImageSupportedForProcessing } from "@html_editor/main/media/image_post_process_plugin";
import { Plugin } from "@html_editor/plugin";
import { withSequence } from "@html_editor/utils/resource";
import { registry } from "@web/core/registry";

export const translateImageOptionSelector = "img";
export const translateDocumentOptionSelector = ".o_file_box";

export class MediaTranslationPlugin extends Plugin {
    static id = "mediaTranslation";

    /** @type {import("plugins").WebsiteResources} */
    resources = {
        builder_options_render_context: {
            translateImageOptionSelector,
            translateDocumentOptionSelector,
        },
        on_will_save_media_dialog_handlers: withSequence(
            5,
            this.onWillSaveMediaDialogHandlers.bind(this)
        ),
        // As long as image options are not available in translation, prevent
        // from modifying the resizeWidth or the mimetype.
        should_optimize_image_predicates: () => false,
        replace_media_dialog_params_processors: (params) => {
            const newParams = this.getMediaDialogProps({ mediaEl: params.node });
            return Object.assign(params, newParams);
        },
    };

    async onWillSaveMediaDialogHandlers(elements, { node }) {
        for (const toProcessEl of elements) {
            if (!toProcessEl || !toProcessEl.tagName === "IMG") {
                continue;
            }
            // TODO: this is a one-to-one "translation" of the image. We bring
            // back from the original image all the manipulations that have been
            // done: shape, resizing, filters... But if the image is different,
            // those options should also be adaptable. We should have
            // translation options to handle the new image exactly like what is
            // possible in the builder.
            const attrsToCopy = [
                "data-oe-translation-state",
                "alt",
                "title",
                "data-savable-attributes",
                "data-translated-attributes-info",
            ];
            const mimetype = await getMimetypeBeforeShape(toProcessEl);
            if (await isImageSupportedForProcessing(toProcessEl, mimetype)) {
                attrsToCopy.push("data-gl-filter", "data-resize-width");
            }
            for (const attr of attrsToCopy) {
                if (node.hasAttribute(attr)) {
                    toProcessEl.setAttribute(attr, node.getAttribute(attr));
                }
            }
            toProcessEl.classList.add("oe_translated");
        }
    }

    getMediaDialogProps({ mediaEl }) {
        const mediaType = this.getMediaType(mediaEl);
        return {
            onlyImages: mediaType === "images",
            noImages: mediaType !== "images",
            visibleTabs: [mediaType.toUpperCase()],
            node: mediaEl,
        };
    }

    getMediaType(el) {
        if (el.matches(translateImageOptionSelector)) {
            return "images";
        }
        if (el.matches(translateDocumentOptionSelector)) {
            return "documents";
        }
    }
}

registry.category("translation-plugins").add(MediaTranslationPlugin.id, MediaTranslationPlugin);
