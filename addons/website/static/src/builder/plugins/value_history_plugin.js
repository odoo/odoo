import { Plugin, shared } from "@html_editor/plugin";
import { registry } from "@web/core/registry";

/**
 * @typedef { Object } ValueHistoryHistoryChanges
 * @property {{
 *     nodeId: import("@html_editor/core/dom_reference_map_plugin").NodeId,
 *     before: string,
 *     after: string,
 * }} form_value
 */

export class ValueHistoryPlugin extends Plugin {
    static id = "valueHistory";
    static dependencies = ["history", "domReferenceMap"];
    static shared = shared(["setValue"]);

    resources = {
        history_changes_properties: {
            form_value: {
                apply: ({ nodeId, after }) => {
                    this.dependencies.domReferenceMap.getNodeById(nodeId).value = after;
                },
                revert: ({ nodeId, before }) => {
                    this.dependencies.domReferenceMap.getNodeById(nodeId).value = before;
                },
            },
        },
    };

    setValue(el, value) {
        const oldValue = el.value;
        this.dependencies.history.stage("form_value", {
            nodeId: this.dependencies.domReferenceMap.register(el),
            before: oldValue,
            after: value,
        });
    }
}

registry.category("website-plugins").add(ValueHistoryPlugin.id, ValueHistoryPlugin);
registry.category("translation-plugins").add(ValueHistoryPlugin.id, ValueHistoryPlugin);
