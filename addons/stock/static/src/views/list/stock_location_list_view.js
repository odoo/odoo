import { registry } from "@web/core/registry";
import { ListRenderer } from "@web/views/list/list_renderer";
import { listView } from "@web/views/list/list_view";

export class StockLocationHierarchyListRenderer extends ListRenderer {
    computeHierarchyDepths() {
        this.visibleLocationIds = new Set(this.props.list.records.map((record) => record.resId));
        return super.computeHierarchyDepths();
    }

    computeHierarchyDepth(record) {
        // Count only visible parents.
        const ancestorIds = this.getHierarchyAncestorIds(record);
        return ancestorIds.filter((id) => this.visibleLocationIds.has(id)).length;
    }

    getFormattedValue(column, record) {
        if (this.mustBeIndented(column, record)) {
            // We don't want to display the `complete_name` in this case because
            // the parent/children relation is already shown by the indentation.
            return super.getFormattedValue({ ...column, name: "name" }, record);
        }
        return super.getFormattedValue(...arguments);
    }

    isDomainIndentationCompatible(domain) {
        const compatibleFields = ["location_id", "usage"];
        return domain.every(
            (leaf) => !Array.isArray(leaf) || leaf.length !== 3 || compatibleFields.includes(leaf[0])
        );
    }

    isGroupByIndentationCompatible(groupBy) {
        const compatibleFields = ["warehouse_id"];
        return groupBy.every((field) => compatibleFields.includes(field));
    }
}

export const StockLocationHierarchyListView = {
    ...listView,
    Renderer: StockLocationHierarchyListRenderer,
};

registry.category("views").add("stock_location_hierarchy_list", StockLocationHierarchyListView);
