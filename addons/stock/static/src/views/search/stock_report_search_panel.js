import { SearchPanel } from "@web/search/search_panel/search_panel";
import { DateTimeInput } from "@web/core/datetime/datetime_input";
import { serializeDateTime } from "@web/core/l10n/dates";
import { proxy } from "@odoo/owl";

export class StockReportSearchPanel extends SearchPanel {
    static template = "stock.StockReportSearchPanel";
    static components = { ...SearchPanel.components, DateTimeInput };

    setup() {
        super.setup(...arguments);
        this.state.selectedWarehouse = false;
        this.dateState = proxy({ inventoryDate: false });
    }

    //---------------------------------------------------------------------
    // Actions / Getters
    //---------------------------------------------------------------------

    get defaultDate() {
        return luxon.DateTime.now().startOf("minute");
    }

    get warehouses() {
        return this.env.searchModel.getWarehouses();
    }

    clearWarehouseContext() {
        this.env.searchModel.clearWarehouseContext();
        this.state.selectedWarehouse = null;
    }

    applyWarehouseContext(warehouse_id) {
        this.env.searchModel.applyWarehouseContext(warehouse_id);
        this.state.selectedWarehouse = warehouse_id;
    }

    onDateApply(date) {
        this.dateState.inventoryDate = date;
        const isoDate = date ? serializeDateTime(date) : false;
        this.env.searchModel.applyDateContext(isoDate);
    }

    clearDate() {
        this.dateState.inventoryDate = false;
        this.env.searchModel.applyDateContext(false);
    }
}
