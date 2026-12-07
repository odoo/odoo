import { EDITOR_MUTATION_TYPES } from "@html_editor/core/dom_observer_plugin";
import { Plugin } from "@html_editor/plugin";
import { closestElement } from "@html_editor/utils/dom_traversal";

/**
 * @typedef {((arg: { sourceEl: HTMLElement, targetEl: HTMLElement }) => void)[]} on_replicated_handlers
 */

export class FieldChangeReplicationPlugin extends Plugin {
    static id = "fieldChangeReplication";
    static dependencies = ["dom", "domReferenceMap"];

    /** @type {import("plugins").BuilderResources} */
    resources = {
        on_pending_mutations_staged_handlers: this.handleMutations.bind(this),
        on_pending_mutations_normalized_handlers: this.onNormalizedPendingMutations.bind(this),
    };

    setup() {
        this.mutationsBySource = new Map();
    }

    /**
     * @param { import("@html_editor/core/dom_observer_plugin").SerializedMutation[] } mutations
     */
    handleMutations(mutations) {
        for (const mutation of mutations) {
            if (
                mutation.isAutomatic ||
                (mutation.type === EDITOR_MUTATION_TYPES.ATTRIBUTES &&
                    mutation.attributeName.startsWith("data-oe-t"))
            ) {
                continue;
            }
            let nodeId = mutation.nodeId;
            // TODO: Wouldn't doing this only for "remove" be enough?
            if (
                [EDITOR_MUTATION_TYPES.ADD, EDITOR_MUTATION_TYPES.REMOVE].includes(mutation.type) &&
                mutation.parentNodeId
            ) {
                nodeId = mutation.parentNodeId;
            }
            const fieldEl = closestElement(
                this.dependencies.domReferenceMap.getNodeById(nodeId),
                "[data-oe-model], [data-oe-translation-source-sha]"
            );
            if (!fieldEl) {
                continue;
            }
            if (!this.mutationsBySource.has(fieldEl)) {
                this.mutationsBySource.set(fieldEl, []);
            }
            this.mutationsBySource.get(fieldEl).push(mutation);
        }
    }

    onNormalizedPendingMutations() {
        const mutationsBySource = this.mutationsBySource;
        this.mutationsBySource = new Map();
        const touchedEls = new Set();
        for (const sourceEl of mutationsBySource.keys()) {
            const selector = this.getSameFieldSelector(sourceEl);

            const targetEls = [...this.editable.querySelectorAll(selector)].filter(
                (targetEl) => targetEl !== sourceEl
            );
            if (targetEls.length) {
                for (const targetEl of targetEls) {
                    const cloneEl = this.cloneSourceForTarget(sourceEl, targetEl);
                    this.dependencies.dom.removeSystemProperties(cloneEl);
                    if (targetEl.innerHTML !== cloneEl.innerHTML) {
                        targetEl.replaceChildren(...cloneEl.childNodes);
                        touchedEls.add(targetEl);
                    }
                    if (
                        targetEl.getAttribute("data-oe-model") === "ir.ui.view" &&
                        targetEl.getAttribute("data-oe-field") === "arch"
                    ) {
                        for (const mutation of mutationsBySource.get(sourceEl)) {
                            if (
                                this.dependencies.domReferenceMap.getNodeById(mutation.nodeId) !==
                                sourceEl
                            ) {
                                continue;
                            }
                            if (mutation.type === EDITOR_MUTATION_TYPES.CLASS_LIST) {
                                targetEl.classList.toggle(mutation.className, mutation.value);
                            } else if (
                                mutation.type === EDITOR_MUTATION_TYPES.ATTRIBUTES &&
                                (this.config.allowedRootAttrs || []).includes(
                                    mutation.attributeName
                                )
                            ) {
                                if (mutation.value === null) {
                                    targetEl.removeAttribute(mutation.attributeName);
                                } else {
                                    targetEl.setAttribute(mutation.attributeName, mutation.value);
                                }
                            }
                        }
                    }
                    this.trigger("on_replicated_handlers", { sourceEl, targetEl });
                }
            }
        }
        for (const touchedEl of touchedEls) {
            this.dependencies.dom.normalize(touchedEl);
        }
    }

    getSameFieldSelector(sourceEl, checkId = true) {
        const same = (attribute, quote = '"') =>
            `[${attribute}=${quote}${sourceEl.getAttribute(attribute)}${quote}]`;
        let selector = "";
        if (sourceEl.getAttribute("data-oe-model")) {
            selector += same("data-oe-model") + same("data-oe-field");
            if (checkId) {
                selector += same("data-oe-id");
            }
        }
        if (sourceEl.getAttribute("data-oe-translation-source-sha")) {
            selector += same("data-oe-translation-source-sha");
        }
        if (sourceEl.getAttribute("data-oe-type")) {
            selector += same("data-oe-type");
        }
        if (sourceEl.getAttribute("data-oe-expression")) {
            selector += same("data-oe-expression");
        } else if (sourceEl.getAttribute("data-oe-xpath")) {
            selector += same("data-oe-xpath");
        }
        if (sourceEl.getAttribute("data-oe-contact-options")) {
            selector += same("data-oe-contact-options", "'");
        }

        if (sourceEl.getAttribute("data-oe-type") === "many2one") {
            selector +=
                ",[data-oe-model]" +
                same("data-oe-type") +
                same("data-oe-many2one-model") +
                same("data-oe-many2one-id");
            selector +=
                ",[data-oe-model][data-oe-field=name]" +
                `[data-oe-model="${sourceEl.getAttribute("data-oe-many2one-model")}"]` +
                `[data-oe-id="${sourceEl.getAttribute("data-oe-many2one-id")}"]`;
        }

        if (sourceEl.getAttribute("data-oe-field") === "name") {
            selector +=
                ",[data-oe-model][data-oe-type=many2one]" +
                `[data-oe-many2one-model="${sourceEl.getAttribute("data-oe-model")}"]` +
                `[data-oe-many2one-id="${sourceEl.getAttribute("data-oe-id")}"]`;
        }
        return selector;
    }

    /**
     * Clones the source element to replicate its content into the target. The
     * branded elements embedded in the source (e.g. a `t-field` inside a view
     * part rendered in a `t-foreach`) are bound to their own record: they are
     * replaced by the matching ones of the target so that the replication does
     * not overwrite the target's records with the source one.
     *
     * @param {HTMLElement} sourceEl
     * @param {HTMLElement} targetEl
     * @returns {HTMLElement}
     */
    cloneSourceForTarget(sourceEl, targetEl) {
        const clonedEl = sourceEl.cloneNode(true);
        const clonedNestedEls = [...clonedEl.querySelectorAll("[data-oe-render-type = 'field']")];
        if (!clonedNestedEls.length) {
            return clonedEl;
        }
        for (const clonedNestedEl of clonedNestedEls) {
            // This is not 100% correct (we querySelector the first field that
            // does not have the correct id but there could be multiple) but it
            // is easy.
            const nestedElSelector = this.getSameFieldSelector(clonedNestedEl, false);
            const targetFieldEl = targetEl.querySelector(nestedElSelector);
            if (targetFieldEl) {
                // targetFieldEl could be removed from the editable
                clonedNestedEl.replaceWith(targetFieldEl.cloneNode(true));
            }
        }
        return clonedEl;
    }
}
