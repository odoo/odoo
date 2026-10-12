import { Plugin, shared } from "@html_editor/plugin";
import { registry } from "@web/core/registry";
import { patch } from "@web/core/utils/patch";
import { BuilderAction } from "@html_builder/core/builder_action";
import {
    setDatasetIfUndefined,
    SetSectionTitlePositionAction,
} from "./dynamic_snippet_option_plugin";
import { SetContainerWidthAction } from "../content_width_option_plugin";
import { updateDynamicCarouselNumberOfElements } from "@website/utils/dynamic_snippets";

/**
 * Whether the number of elements per slide of a dynamic carousel may be
 * adapted to its layout (content width, section title position). Return
 * `false` for carousels where that number is chosen by the user.
 *
 * @typedef {((carouselEl: HTMLElement) => boolean | undefined)[]} can_adapt_items_per_slide_predicates
 */

export class DynamicSnippetCarouselOptionPlugin extends Plugin {
    static id = "dynamicSnippetCarouselOption";
    static shared = shared([
        "setOptionsDefaultValues",
        "updateTemplateSnippetCarousel",
        "getModelNameFilter",
    ]);
    static dependencies = ["dynamicSnippetOption"];
    modelNameFilter = "";
    /** @type {import("plugins").WebsiteResources} */
    resources = {
        builder_actions: {
            SetCarouselSliderSpeedAction,
        },
        on_dynamic_snippet_template_updated_handlers: this.onTemplateUpdated.bind(this),
        on_snippet_dropped_handlers: this.onSnippetDropped.bind(this),
    };
    getModelNameFilter() {
        return this.modelNameFilter;
    }
    onTemplateUpdated({ el, template }) {
        if (el.matches(".s_dynamic_snippet_carousel")) {
            this.updateTemplateSnippetCarousel(el, template);
        }
    }
    updateTemplateSnippetCarousel(el, template) {
        if (template.rowPerSlide) {
            el.dataset.rowPerSlide = template.rowPerSlide;
        } else {
            delete el.dataset.rowPerSlide;
        }
    }
    async onSnippetDropped({ snippetEl }) {
        if (snippetEl.matches(".s_dynamic_snippet_carousel")) {
            await this.setOptionsDefaultValues(snippetEl, this.modelNameFilter);
        }
    }
    async setOptionsDefaultValues(snippetEl, modelNameFilter, contextualFilterDomain = []) {
        await this.dependencies.dynamicSnippetOption.setOptionsDefaultValues(
            snippetEl,
            modelNameFilter,
            contextualFilterDomain
        );
        setDatasetIfUndefined(snippetEl, "carouselInterval", "5000");
    }
}

export class SetCarouselSliderSpeedAction extends BuilderAction {
    static id = "setCarouselSliderSpeed";
    apply({ editingElement, value }) {
        editingElement.dataset.carouselInterval = value * 1000;
    }
    getValue({ editingElement }) {
        return editingElement.dataset.carouselInterval === undefined
            ? undefined
            : editingElement.dataset.carouselInterval / 1000;
    }
}

/**
 * Adapt the number of elements per slide of the dynamic carousel containing
 * `el` to its new layout, unless that carousel does not allow it.
 *
 * @param {BuilderAction} action
 * @param {HTMLElement} el
 */
function adaptCarouselNumberOfElements(action, el) {
    const carouselEl = el.closest(".o_dynamic_carousel_snippet");
    if (
        carouselEl &&
        (action.checkPredicates("can_adapt_items_per_slide_predicates", carouselEl) ?? true)
    ) {
        updateDynamicCarouselNumberOfElements(carouselEl);
    }
}

patch(SetContainerWidthAction.prototype, {
    apply({ editingElement: el }) {
        super.apply(...arguments);
        adaptCarouselNumberOfElements(this, el);
    },
});

patch(SetSectionTitlePositionAction.prototype, {
    apply({ editingElement: el }) {
        super.apply(...arguments);
        adaptCarouselNumberOfElements(this, el);
    },
});

registry
    .category("website-plugins")
    .add(DynamicSnippetCarouselOptionPlugin.id, DynamicSnippetCarouselOptionPlugin);
