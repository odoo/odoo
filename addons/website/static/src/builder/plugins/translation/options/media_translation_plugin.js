import { getMimetypeBeforeShape } from "@html_builder/utils/image";
import { isImageSupportedForProcessing } from "@html_editor/main/media/image_post_process_plugin";
import { Plugin } from "@html_editor/plugin";
import { withSequence } from "@html_editor/utils/resource";
import { registry } from "@web/core/registry";

export const translateImageOptionSelector = "img.o_savable_attribute";
export const translateDocumentOptionSelector = ".o_file_box";

export class MediaTranslationPlugin extends Plugin {
    static id = "mediaTranslation";
    static dependencies = ["history"];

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

    setup() {
        this.savingMap = {
            images: this.saveImage.bind(this),
        };
    }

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
            const dataAttrsToCopy = ["oeTranslationState"];
            const mimetype = await getMimetypeBeforeShape(toProcessEl);
            if (await isImageSupportedForProcessing(toProcessEl, mimetype)) {
                dataAttrsToCopy.push("glFilter", "resizeWidth");
            }
            for (const dataAttr of dataAttrsToCopy) {
                if (node.dataset[dataAttr]) {
                    toProcessEl.dataset[dataAttr] = node.dataset[dataAttr];
                }
            }
        }
    }

    getMediaDialogProps({ mediaEl }) {
        const mediaType = this.getMediaType(mediaEl);
        return {
            onlyImages: mediaType === "images",
            noImages: mediaType !== "images",
            visibleTabs: [mediaType.toUpperCase()],
            node: mediaEl,
            save:
                mediaType === "documents"
                    ? null
                    : (newMediaEl) => {
                          this.savingMap[mediaType](mediaEl, newMediaEl);
                          mediaEl.classList.add("oe_translated");
                          this.trigger("on_media_replaced_handlers", { newMediaEl: mediaEl });
                          this.dependencies.history.commit(); // Needed for the dblclick
                      },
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

    saveImage(editingElement, newImgEl) {
        // Replicate all attributes from the new image to the current element,
        // so that the translations are linked to the original element on save.
        const attributesToKeep = ["alt", "title"];
        for (const attr of [...editingElement.attributes]) {
            if (!attributesToKeep.includes(attr.name)) {
                editingElement.removeAttribute(attr.name);
            }
        }
        for (const attr of newImgEl.attributes) {
            if (!attributesToKeep.includes(attr.name)) {
                editingElement.setAttribute(attr.name, attr.value);
            }
        }
    }
}

registry.category("translation-plugins").add(MediaTranslationPlugin.id, MediaTranslationPlugin);
