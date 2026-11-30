import { Plugin } from "@html_editor/plugin";
import { selectElements } from "@html_editor/utils/dom_traversal";
import { registry } from "@web/core/registry";

const FIELD_SELECTOR = "[data-oe-expression]"; // to change
const SCOPE_SELECTOR = "[data-field-scope]";

export class FieldScopePlugin extends Plugin {
    static id = "fieldScope";
    resources = {
        dropzone_selector_processors: this.fieldSelectorProcessor.bind(this),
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
            return fieldEls.every((fieldEl) => this.isFieldSupportedInArea(fieldEl, selectorEl));
        });
        return filteredSelectorEls;
    }

    isFieldSupportedInArea(fieldEl, areaEl) {
        const oeExpression = fieldEl.dataset["oeExpression"];
        const fieldModel = fieldEl.dataset["oeModel"];
        const fieldId = fieldEl.dataset["oeId"];
        const fieldExpression = oeExpression.split(".")[0]; // Be carefull to chaining i.e. <div t-field="website.default_lang_id.name"/>
        const scopeCheckedArea = JSON.parse(areaEl.dataset.fieldScope);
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
