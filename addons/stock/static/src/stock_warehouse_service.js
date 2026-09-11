import { registry } from "@web/core/registry";
import { rpcBus } from "@web/core/network/rpc";

registry.category("services").add("stock_warehouse", {
    dependencies: ["bus_service", "menu"],
    start(env, { bus_service, menu }) {
        bus_service.subscribe("stock_group_sync", () => {
            rpcBus.trigger("CLEAR-CACHES");
            menu.reload();
        });
    },
});
