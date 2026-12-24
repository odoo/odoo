import { BuilderAction } from "@html_builder/core/builder_action";
import { Plugin, shared } from "@html_editor/plugin";
import { selectElements } from "@html_editor/utils/dom_traversal";
import { parseHTML } from "@html_editor/utils/html";
import { rpc } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { FieldSelectorDialog } from "./field_selector_dialog";

const FIELD_SELECTOR = "[data-oe-render-type='field']";
const SCOPE_SELECTOR = "[data-oe-allowed-record-expressions]";

/**
 * @param {HTMLElement} el
 * @returns {Object|null}
 */
function getClosestScope(el) {
    const scopeEl = el.closest(SCOPE_SELECTOR);
    return scopeEl ? JSON.parse(scopeEl.dataset.oeAllowedRecordExpressions) : null;
}

// Should this file be in website or html_builder?
// We should also do something for the copy/paste
export class FieldScopePlugin extends Plugin {
    static id = "fieldScope";
    static dependencies = ["setup_editor_plugin"];
    static shared = shared(["selectField"]);
    /** @type {import("plugins").WebsiteResources} */
    resources = {
        so_content_addition_selectors: [".s_field"],
        content_not_editable_selectors: "[data-oe-render-type = 'field']:not(.o_savable)",
        dropzone_selector_processors: this.dropzoneSelectorProcessor.bind(this),
        on_snippet_dropped_handlers: this.onSnippetDropped.bind(this),
        builder_actions: {
            ChangeFieldAction,
        },
    };

    dropzoneSelectorProcessor(selectorEls, draggedEl) {
        // An area is valid if it can accept all the fields of a dragged element
        const fieldEls = selectElements(draggedEl, FIELD_SELECTOR);
        if (!fieldEls.length) {
            if (draggedEl.matches(".s_field")) {
                return selectorEls.filter((selectorEl) => selectorEl.closest(SCOPE_SELECTOR));
            }
            return selectorEls;
        }
        return selectorEls.filter((selectorEl) => {
            const scope = getClosestScope(selectorEl);
            return (
                !!scope && fieldEls.every((fieldEl) => this.isFieldSupportedInArea(fieldEl, scope))
            );
        });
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

    async onSnippetDropped({ snippetEl }) {
        if (!snippetEl.matches(".s_field")) {
            return;
        }
        const fieldEl = await this.selectField(snippetEl, !snippetEl.matches(".s_custom_snippet"));
        if (!fieldEl) {
            return true;
        }
        snippetEl.replaceChildren(fieldEl);
    }

    /**
     *
     * @param {HTMLElement} fieldSnippetEl a `.s_field` element
     * @returns {Promise<HTMLElement|undefined>} the rendered field, or
     *  undefined if the user discarded the dialog
     */
    async selectField(fieldSnippetEl, openDialog = true) {
        const scope = getClosestScope(fieldSnippetEl);
        if (!scope) {
            return;
        }
        const records = Object.fromEntries(
            Object.entries(scope).map(([recordExpression, modelId]) => {
                const [model, resId] = modelId.split(",");
                return [recordExpression, { model, resId: parseInt(resId) }];
            })
        );
        const currentFieldEl = fieldSnippetEl.querySelector(FIELD_SELECTOR);
        // `data-oe-default` is the serialized body of the `t-field`, which is
        // itself markup (see `render_field`): decode it twice to get the text.
        // TODO: check this default value part
        const currentDefault = currentFieldEl?.dataset.oeDefault;
        const defaultValue = currentDefault
            ? parseHTML(this.document, parseHTML(this.document, currentDefault).textContent)
                  .textContent
            : undefined;
        let fieldEl;
        if (openDialog) {
            await new Promise((resolve) => {
                this.services.dialog.add(
                    FieldSelectorDialog,
                    {
                        records,
                        expression: currentFieldEl?.dataset.oeExpression,
                        defaultValue,
                        confirm: async (recordExpression, fieldName, newDefaultValue) => {
                            const { model, resId } = records[recordExpression];
                            fieldEl = await this.renderField(
                                model,
                                resId,
                                `${recordExpression}.${fieldName}`,
                                newDefaultValue
                            );
                        },
                    },
                    { onClose: resolve }
                );
            });
        } else {
            // TODO; check customFieldEl.textContent: it should probably be data-oe-default
            const customFieldEl = fieldSnippetEl.querySelector(FIELD_SELECTOR);
            fieldEl = await this.renderField(
                customFieldEl.dataset.oeModel,
                customFieldEl.dataset.oeId,
                customFieldEl.dataset.oeExpression,
                customFieldEl.textContent
            );
        }
        return fieldEl;
    }

    /**
     * @param {string} model
     * @param {number} resId
     * @param {string} expression e.g. `product.name`
     * @param {string} [defaultValue] text displayed when the field is empty
     * @returns {Promise<HTMLElement>} the rendered field, with its branding
     */
    async renderField(model, resId, expression, defaultValue) {
        const html = await rpc("/website/field/render", {
            model,
            res_id: resId,
            expression,
            default_value: defaultValue || null,
        });
        const fieldEl = parseHTML(this.document, html).firstElementChild;

        //it could at least be readonly
        if (this.dependencies.setup_editor_plugin.isSavableElement(fieldEl)) {
            fieldEl.classList.add("o_savable");
        }
        return fieldEl;
    }
}

export class ChangeFieldAction extends BuilderAction {
    static id = "changeField";
    static dependencies = ["fieldScope"];
    async load({ editingElement }) {
        return this.dependencies.fieldScope.selectField(editingElement);
    }
    apply({ editingElement, loadResult: fieldEl }) {
        if (fieldEl) {
            editingElement.replaceChildren(fieldEl);
        }
    }
}

registry.category("website-plugins").add(FieldScopePlugin.id, FieldScopePlugin);
