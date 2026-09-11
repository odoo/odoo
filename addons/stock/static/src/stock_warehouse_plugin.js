import { BusPlugin } from "@bus/services/bus_plugin";
import { onWillDestroy, Plugin, usePlugin } from "@odoo/owl";
import { rpcBus } from "@web/core/network/rpc";
import { services } from "@web/core/services";
import { MenuPlugin } from "@web/webclient/menus/menu_plugin";

export class StockWarehousePlugin extends Plugin {
    setup() {
        const bus = usePlugin(BusPlugin);
        const menus = usePlugin(MenuPlugin);
        const unsubscribe = bus.subscribe("stock_group_sync", () => {
            rpcBus.trigger("CLEAR-CACHES");
            menus.reload();
        });
        onWillDestroy(unsubscribe);
    }
}
services.add(StockWarehousePlugin);
