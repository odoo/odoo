import { signal } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { SelectionField, selectionField } from "@web/views/fields/selection/selection_field";

export class ChartTemplateSelection extends SelectionField {
    static template = "account.ChartTemplateSelection";

    isSearching = signal(false);

    setup() {
        super.setup();
        this.tree = this.sortAsTree(super.options, this.props.record.data.chart_template_hierarchy);
    }

    get options() {
        return this.tree.options;
    }

    getDepth(code) {
        return this.isSearching() ? 0 : this.tree.depths[code] || 0;
    }

    onSearch(searchString) {
        this.isSearching.set(Boolean(searchString));
    }

    sortAsTree(options, parents) {
        const codes = new Set(options.map(([code]) => code));
        // Charts without a known parent are the roots, grouped under ""
        const childrenOf = Object.groupBy(options, ([code]) =>
            codes.has(parents[code]) ? parents[code] : ""
        );
        const tree = { options: [], depths: {} };
        const addChildren = (parent, depth) => {
            for (const option of childrenOf[parent] || []) {
                tree.options.push(option);
                tree.depths[option[0]] = depth;
                addChildren(option[0], depth + 1);
            }
        };
        addChildren("", 0);
        return tree;
    }
}

export const chartTemplateSelection = {
    ...selectionField,
    component: ChartTemplateSelection,
    supportedTypes: ["selection"],
    fieldDependencies: [{ name: "chart_template_hierarchy", type: "json", readonly: true }],
};

registry.category("fields").add("chart_template_selection", chartTemplateSelection);
