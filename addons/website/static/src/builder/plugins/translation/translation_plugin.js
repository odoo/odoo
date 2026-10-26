import { Plugin, shared } from "@html_editor/plugin";
import { registry } from "@web/core/registry";
import { withSequence } from "@html_editor/utils/resource";
import { makeContentsInline, unwrapContents } from "@html_editor/utils/dom";
import { closestElement } from "@html_editor/utils/dom_traversal";
import {
    PropertyAndAttributeValueAction,
    SelectTextareaValueAction,
} from "@website/builder/plugins/form/form_option_plugin";

/**
 * @typedef {{[attributeName: string]: AttributeTranslationInfo}} ElementTranslationInfo
 *
 * @typedef {Object} AttributeTranslationInfo
 * @property {string} oeModel
 * @property {string} oeId
 * @property {string} oeField
 * @property {string} oeTranslationState
 * @property {string} oeTranslationSourceSha
 * @property {string} translation
 */

export class TranslationPlugin extends Plugin {
    static id = "translation";
    static dependencies = ["valueHistory"];
    static shared = shared([
        "getDirtyAttributeTranslationsInfo",
        "readTranslatedAttribute",
        "writeTranslatedAttribute",
    ]);

    /** @type {import("plugins").WebsiteResources} */
    resources = {
        force_background_translation_state_selectors: "a.nav-link",
        on_replicated_handlers: ({ sourceEl, targetEl }) => {
            targetEl.classList.toggle("o_dirty", sourceEl.classList.contains("o_dirty"));
        },
        on_editor_started_handlers: withSequence(-5, () => {
            this.handleSelectTranslation(this.editable);
            this.prepareTranslatedAttributes();
            this.markSavableAttributes();
        }),
        builder_options_pre_processors: this.preProcessBuilderOptions.bind(this),
        dirty_trackers: {
            selector: ".o_savable_attribute",
            dirtyClass: "oe_translated",
            match: "self",
        },
        fragment_to_insert_processors: withSequence(20, (fragment) => {
            makeContentsInline(fragment);
            for (const el of fragment.querySelectorAll(this.nonTranslatedSelector)) {
                unwrapContents(el);
            }
            return fragment;
        }),
        properties: {
            predicate: (node) => closestElement(node, ".o_translation_select"),
            plaintext: true,
        },
        builder_actions: { PropertyAndAttributeValueAction, SelectTextareaValueAction },
    };

    setup() {
        this.nonTranslatedSelector = `:not(${this.config.translatedElementsSelector}), .o_not_translate_inline`;
    }

    preProcessBuilderOptions(optionsEl) {
        this.translateAttrTargets = [];
        for (const optionForAttributeEl of optionsEl.querySelectorAll("[translateAttr]")) {
            const attrs = optionForAttributeEl.getAttribute("translateAttr").split(" ");
            optionForAttributeEl.removeAttribute("translateAttr");
            const attrSelector = attrs
                .map((attr) => `[data-savable-attributes~="${attr}"]`)
                .join("");

            const target = optionForAttributeEl.getAttribute("translateAttrTarget");
            optionForAttributeEl.removeAttribute("translateAttrTarget");

            const selector = optionForAttributeEl.getAttribute("selector");
            optionForAttributeEl.setAttribute(
                "selector",
                selector + (target ? `:has(:is(${target})${attrSelector})` : attrSelector)
            );
            optionForAttributeEl.setAttribute("editableOnly", "false");
            this.translateAttrTargets.push({ attrs, selector, target });
        }
        return optionsEl;
    }

    /**
     * On each element, prepare the translated attributes:
     *  - extract the original translations and the translation informations
     *    from the attribute itself, the `data-oe-translate-XXX` attribute, or
     *    the `textContent` of textarea (which we consider as fake attribute)
     *  - write the translations in their attributes
     *  - write the info map (which is a `ElementTranslationInfo`) as json
     *    in `data-translated-attributes-info`
     */
    prepareTranslatedAttributes() {
        const translationRegex =
            /^\s*(?<startTag><span [^>]*data-oe-translation-source-sha="([^"]+)"[^>]*>)(?<content>[\s\S]*?)(?<endTag><\/span>)\s*$/;
        for (const el of this.editable.querySelectorAll("*")) {
            const translatedAttributesInfo = {};
            const allAttrs = el.matches("textarea")
                ? [...el.getAttributeNames(), "textContent"]
                : el.getAttributeNames();
            for (const attr of allAttrs) {
                if (attr.startsWith("data-oe-translate-")) {
                    // The `data-oe-translate-XX` attributes are handled when handling the `XX` attributes
                    continue;
                }
                const oeTranslatedAttr = "data-oe-translate-" + attr;
                const hasOeTranslated = el.hasAttribute(oeTranslatedAttr);
                const isTextContent = attr === "textContent";
                const match = (
                    isTextContent
                        ? el.textContent
                        : el.getAttribute(hasOeTranslated ? oeTranslatedAttr : attr)
                ).match(translationRegex);
                if (!match) {
                    continue;
                }
                const { content, startTag, endTag } = match.groups;
                const translation = hasOeTranslated ? el.getAttribute(attr) : content;
                const info = new DOMParser()
                    .parseFromString(startTag + endTag, "text/html")
                    .querySelector("[data-oe-translation-source-sha]").dataset;
                translatedAttributesInfo[attr] = { ...info, translation };
                if (hasOeTranslated) {
                    el.removeAttribute(oeTranslatedAttr);
                } else if (isTextContent) {
                    el.textContent = translation;
                } else {
                    el.setAttribute(attr, translation);
                }
                if (isTextContent || attr === "value") {
                    el.value = translation;
                }
                el.classList.remove("o_text_content_invisible");
            }
            if (Object.keys(translatedAttributesInfo).length) {
                el.dataset.translatedAttributesInfo = JSON.stringify(translatedAttributesInfo);
            }
        }
    }

    /**
     * For elements with translated attributes which can be edited, add the
     * class `o_savable_attribute`, list the savable attributes in
     * `data-savable-attributes`, and set the `data-oe-translation-state`.
     */
    markSavableAttributes() {
        for (const el of this.editable.querySelectorAll("[data-translated-attributes-info]")) {
            const info = JSON.parse(el.dataset.translatedAttributesInfo);
            const translatedAttributes = Object.keys(info);
            const savableAttributes = translatedAttributes.filter((translatedAttr) =>
                this.translateAttrTargets.some(
                    ({ attrs, selector, target }) =>
                        attrs.includes(translatedAttr) &&
                        (target
                            ? el.matches(target) && el.closest(selector)
                            : el.matches(selector)) &&
                        attrs.every((attr) => translatedAttributes.includes(attr))
                )
            );
            if (
                savableAttributes.length &&
                (!el.closest(".o_not_editable") || el.classList.contains("o_editable_media"))
            ) {
                el.dataset.savableAttributes = savableAttributes.join(" ");
                el.classList.add("o_savable_attribute");
                if (el.matches("textarea, input")) {
                    // We want those elements to be translated by the sidebar,
                    // not by editing the input.
                    el.setAttribute("readonly", "");
                }
                if (el.matches("input[type=hidden].o_translatable_input_hidden")) {
                    el.setAttribute("type", "text");
                }
                const hasTranslated = savableAttributes.some(
                    (attr) => info[attr].oeTranslationState === "translated"
                );
                el.dataset.oeTranslationState = hasTranslated ? "translated" : "to_translate";
            }
        }
    }

    /**
     * Hack: we add a temporary element to handle <option> translations directly
     * inside the page.
     *
     * @param {HTMLElement} containerEl
     */
    handleSelectTranslation(containerEl) {
        const selectEls = containerEl.querySelectorAll(
            "select:has(> option > [data-oe-translation-source-sha])"
        );
        for (const selectEl of selectEls) {
            const selectTranslationEl = document.createElement("div");
            selectTranslationEl.className = "o_translation_select form-control";
            for (const optionEl of selectEl.options) {
                const optionTranslationEl = document.createElement("div");
                optionTranslationEl.replaceChildren(...optionEl.childNodes);
                selectTranslationEl.appendChild(optionTranslationEl);
            }
            selectEl.before(selectTranslationEl);
        }
    }

    readTranslatedAttribute(el, attr) {
        return attr === "textContent" ? el.textContent : el.getAttribute(attr);
    }
    writeTranslatedAttribute(el, attr, value) {
        if (attr === "textContent") {
            el.textContent = value;
        } else {
            el.setAttribute(attr, value);
        }
        if (attr === "textContent" || attr === "value") {
            this.dependencies.valueHistory.setValue(el, value);
        }
    }

    /**
     * Gets the modified translations info
     * @returns {AttributeTranslationInfo[]}
     */
    getDirtyAttributeTranslationsInfo() {
        const dirtyInfo = [];
        for (const el of this.editable.querySelectorAll("[data-translated-attributes-info]")) {
            const translatedAttributesInfo = JSON.parse(el.dataset.translatedAttributesInfo);
            for (const [attr, info] of Object.entries(translatedAttributesInfo)) {
                const translation = this.readTranslatedAttribute(el, attr);
                if (info.translation !== translation) {
                    dirtyInfo.push({ ...info, translation });
                }
            }
        }
        return dirtyInfo;
    }
}

registry.category("translation-plugins").add(TranslationPlugin.id, TranslationPlugin);
