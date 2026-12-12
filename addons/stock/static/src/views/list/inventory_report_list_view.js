import { listView } from "@web/views/list/list_view";
import { InventoryReportListModel } from "./inventory_report_list_model";
import { InventoryListRenderer } from "./inventory_report_list_renderer";
import { InventoryReportListController } from "./inventory_report_list_controller";
import { registry } from "@web/core/registry";

export const InventoryReportListView = {
    ...listView,
    Controller: InventoryReportListController,
    Renderer: InventoryListRenderer,
    Model: InventoryReportListModel,
};

registry.category("views").add('inventory_report_list', InventoryReportListView);
