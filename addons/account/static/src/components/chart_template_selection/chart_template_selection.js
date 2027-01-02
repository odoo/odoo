import { computed, signal } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { SelectionField, selectionField } from "@web/views/fields/selection/selection_field";

export class ChartTemplateSelection extends SelectionField {
    static template = "account.ChartTemplateSelection";

    isSearching = signal(false);
    indentedOptions = computed(() =>
        this.buildIndentedOptions(
            super.options,
            this.props.record.data.chart_template_parent_mapping
        )
    );

    get options() {
        return Object.values(this.indentedOptions()).map(({ value, label }) => [value, label]);
    }

    getDepth(code) {
        return this.isSearching() ? 0 : this.indentedOptions()[code]?.depth || 0;
    }

    onSearch(searchString) {
        this.isSearching.set(Boolean(searchString));
    }

    buildIndentedOptions(options, parents_mapping) {
        const codes = new Set(options.map(([code]) => code));
        const childrenOf = Object.groupBy(options, ([code]) =>
            codes.has(parents_mapping[code]) ? parents_mapping[code] : ""
        );
        const indentedChoices = {};
        const addChildren = (parent, depth) => {
            for (const option of childrenOf[parent] || []) {
                indentedChoices[option[0]] = {
                    value: option[0],
                    label: option[1],
                    depth,
                };
                addChildren(option[0], depth + 1);
            }
        };
        addChildren("", 0);
        return indentedChoices;
    }
}

export const chartTemplateSelection = {
    ...selectionField,
    component: ChartTemplateSelection,
    supportedTypes: ["selection"],
    fieldDependencies: [{ name: "chart_template_parent_mapping", type: "json", readonly: true }],
};

registry.category("fields").add("chart_template_selection", chartTemplateSelection);
