import { computed } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { ListRenderer } from "@web/views/list/list_renderer";
import { listView } from "@web/views/list/list_view";

export class StockLocationHierarchyListRenderer extends ListRenderer {
    static recordRowTemplate = "stock.StockLocationHierarchyListRenderer.RecordRow";

    hierarchyIndentationEnabled = computed(() => {
        const { list } = this.props;
        return (
            list.orderBy.length === 0 && // avoid indentation in case of ordering
            this.isGroupByIndentationCompatible(list.groupBy) &&
            this.isDomainIndentationCompatible(list.domain)
        );
    });
    hierarchyDepths = computed(() => {
        const depths = new Map();
        if (this.hierarchyIndentationEnabled()) {
            const { records } = this.props.list;
            const visibleLocationIds = new Set(records.map((record) => record.data.id));
            for (const record of records) {
                depths.set(record.id, this._computeHierarchyDepth(record, visibleLocationIds));
            }
        }
        return depths;
    });

    _computeHierarchyDepth(record, visibleLocationIds) {
        const currentPath = record.data.parent_path;
        if (!currentPath) {
            return 0;
        }
        const allLocationIds = currentPath.split("/");
        allLocationIds.pop(); // Remove last element which is an empty string.
        let invisibleParentsCount = 0;
        for (const id of allLocationIds) {
            if (!visibleLocationIds.has(Number(id))) {
                invisibleParentsCount++;
            }
        }
        return allLocationIds.length - 1 - invisibleParentsCount;
    }

    getHierarchyDepth(record) {
        return this.hierarchyDepths().get(record.id) || 0;
    }

    getCellStyle(column, record) {
        if (this.mustBeIndented(column, record)) {
            const depth = this.getHierarchyDepth(record);
            if (depth > 0) {
                return `padding-inline-start: ${depth * 1.5}%;`;
            }
        }
    }

    getFormattedValue(column, record) {
        if (this.mustBeIndented(column, record) && this.getHierarchyDepth(record) > 0) {
            record.data.complete_name = record.data.name;
        }
        return super.getFormattedValue(...arguments);
    }

    mustBeIndented(column, record) {
        return this.hierarchyIndentationEnabled() &&
            column.name === "complete_name" &&
            record.data.parent_path;
    }

    isDomainIndentationCompatible(domain) {
        if (domain.length > 0) {
            const compatibleFields = ["location_id", "usage"];
            for (const leaf of domain) {
                if (Array.isArray(leaf) && leaf.length === 3) {
                    if (!compatibleFields.includes(leaf[0])) {
                        return false;
                    }
                }
            }
        }
        return true;
    }

    isGroupByIndentationCompatible(groupBy) {
        if (this.props.list.groupBy.length > 0) {
            const compatibleFields = ["warehouse_id"];
            for (const field of groupBy) {
                if (!compatibleFields.includes(field)) {
                    return false;
                }
            }
        }
        return true;
    }
}

export const StockLocationHierarchyListView = {
    ...listView,
    Renderer: StockLocationHierarchyListRenderer,
};

registry.category("views").add("stock_location_hierarchy_list", StockLocationHierarchyListView);
