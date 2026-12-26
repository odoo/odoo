import { Dropdown } from "@web/core/dropdown/dropdown";
import { ListController } from "@web/views/list/list_controller";

export class InventoryReportListController extends ListController {
    static template = "stock.InventoryReportListView";

    static components = {
        ...ListController.components,
        Dropdown,
    };
}
