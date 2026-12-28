import { Plugin } from "@html_editor/plugin";
import { selectElements } from "@html_editor/utils/dom_traversal";
import { registry } from "@web/core/registry";

const FIELD_SELECTOR = "[data-oe-render-type='field']";
const SCOPE_SELECTOR = "[data-oe-allowed-record-expressions]";

// Should this file be in website or html_builder?
// We should also do something for the copy/paste
export class FieldScopePlugin extends Plugin {
    static id = "fieldScope";
    resources = {
        dropzone_selector_processors: this.fieldSelectorProcessor.bind(this),
        content_not_editable_selectors: "[data-oe-render-type = 'field']:not(.o_savable)",
    };

    fieldSelectorProcessor(selectorEls, draggedEl) {
        // An area is valid if it can accept all the fields of a dragged element
        const fieldEls = selectElements(draggedEl, FIELD_SELECTOR);
        if (!fieldEls.length) {
            return selectorEls;
        }
        const filteredSelectorEls = selectorEls.filter((selectorEl) => {
            const scopeSelectorEl = selectorEl.closest(SCOPE_SELECTOR);
            if (!scopeSelectorEl) {
                return false;
            }
            return fieldEls.every((fieldEl) =>
                this.isFieldSupportedInArea(
                    fieldEl,
                    JSON.parse(scopeSelectorEl.dataset.oeAllowedRecordExpressions)
                )
            );
        });
        return filteredSelectorEls;
    }

    isFieldSupportedInArea(fieldEl, scopeCheckedArea) {
        const oeExpression = fieldEl.dataset["oeExpression"];
        const fieldModel = fieldEl.dataset["oeModel"];
        const fieldId = fieldEl.dataset["oeId"];
        const fieldExpression = oeExpression.split(".")[0]; // Be carefull to chaining i.e. <div t-field="website.default_lang_id.name"/>
        const scopeModelId = scopeCheckedArea[fieldExpression];
        if (scopeModelId) {
            const [scopeModel, scopeId] = scopeModelId.split(",");
            if (scopeModel === fieldModel && scopeId === fieldId) {
                return true;
            }
        }
        return false;
    }
}

registry.category("website-plugins").add(FieldScopePlugin.id, FieldScopePlugin);
