import { BusMonitoringPlugin } from "@bus/services/bus_monitoring_plugin";
import { StorePlugin } from "@mail/core/common/store_plugin";
import { Component, Plugin, usePlugin } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { services } from "@web/core/services";

export class BusConnectionAlert extends Component {
    static template = "mail.BusConnectionAlert";

    setup() {
        this.busMonitoring = usePlugin(BusMonitoringPlugin);
        this.store = usePlugin(StorePlugin);
    }
}

export class BusConnectionAlertPlugin extends Plugin {
    setup() {
        registry
            .category("main_components")
            .add("bus.ConnectionAlert", { Component: BusConnectionAlert });
    }
}
services.add(BusConnectionAlertPlugin);
