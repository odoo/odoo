import { SearchModel } from "@web/search/search_model";
import { debounce } from "@web/core/utils/timing";
import { UIPlugin } from "@web/core/ui/ui_plugin";
import { usePlugin } from "@odoo/owl";


export class StockOrderpointSearchModel extends SearchModel {
    static DEBOUNCE_DELAY = 500;

    setup(services) {
        super.setup(services);
        this.ui = usePlugin(UIPlugin);
        this.applyGlobalHorizonDays = debounce(
            this.applyGlobalHorizonDays.bind(this),
            StockOrderpointSearchModel.DEBOUNCE_DELAY
        );
    }

    async applyGlobalHorizonDays(globalHorizonDays) {
        this.ui.block();
        this.globalContext().global_horizon_days = globalHorizonDays;
        await this.orm.call("stock.warehouse.orderpoint", "action_open_orderpoints", [], {
            context: {
                ...this.context,
                force_orderpoint_recompute: true,
            }
        });
        await this._fetchSections(this.categories, this.filters);
        this._notify({ force: true });
        this.ui.unblock();
    }
}
