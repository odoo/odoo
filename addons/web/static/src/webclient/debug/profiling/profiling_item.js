import { Component, Plugin, usePlugin, onWillDestroy } from "@odoo/owl";
import { DebugModePlugin } from "@web/core/debug_mode_plugin";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { registry } from "@web/core/registry";
import { services } from "@web/core/services";
import { ActionPlugin } from "@web/webclient/actions/action_plugin";
import { ProfilingPlugin } from "./profiling_plugin";

export class ProfilingItem extends Component {
    static components = { DropdownItem };
    static template = "web.DebugMenu.ProfilingItem";

    setup() {
        this.profiling = usePlugin(ProfilingPlugin);
        this.action = usePlugin(ActionPlugin);
    }

    changeParam(param, ev) {
        this.profiling.setParam(param, ev.target.value);
    }

    toggleParam(param) {
        const value = this.profiling.params()[param];
        this.profiling.setParam(param, !value);
    }

    openProfiles() {
        this.action.doAction("base.action_menu_ir_profile");
    }
}

export class ProfilingItemPlugin extends Plugin {
    #debugMode = usePlugin(DebugModePlugin);

    setup() {
        if (!this.#debugMode.isActive()) {
            return;
        }
        const debugRegistry = registry.category("debug").category("default");
        debugRegistry.add("profilingItem", () => ({
            type: "component",
            Component: ProfilingItem,
            sequence: 570,
            section: "tools",
        }));
        onWillDestroy(() => debugRegistry.remove("profilingItem"));
    }
}

services.add(ProfilingItemPlugin);
