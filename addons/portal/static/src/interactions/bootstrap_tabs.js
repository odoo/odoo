import { usePlugin } from "@odoo/owl";
import { Interaction } from "@web/public/interaction";
import { registry } from "@web/core/registry";
import { BootstrapInstance } from "@web/core/utils/bootstrap_plugin";

// See Bootstrap's tab.js
const TAB_SELECTOR = '[data-bs-toggle="tab"], [data-bs-toggle="pill"], [data-bs-toggle="list"]';

export class BootstrapTabs extends Interaction {
    static selector = "[role='tablist']";
    static selectorHas = TAB_SELECTOR;

    setup() {
        this.bootstrap = usePlugin(BootstrapInstance);
    }
    start() {
        for (const tabEl of this.el.querySelectorAll(`:is(${TAB_SELECTOR})[role='tab'].active`)) {
            this.bootstrap.getOrCreateInstance(window.Tab, tabEl);
        }
    }
}

registry.category("public.interactions").add("portal.bootstrap_tabs", BootstrapTabs);
