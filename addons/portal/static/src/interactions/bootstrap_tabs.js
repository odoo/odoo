import { Interaction } from "@web/public/interaction";
import { registry } from "@web/core/registry";

// See Bootstrap's tab.js
const TAB_SELECTOR = '[data-bs-toggle="tab"], [data-bs-toggle="pill"], [data-bs-toggle="list"]';

export class BootstrapTabs extends Interaction {
    static selector = "[role='tablist']";
    static selectorHas = TAB_SELECTOR;

    start() {
        for (const tabEl of this.el.querySelectorAll(`:is(${TAB_SELECTOR})[role='tab'].active`)) {
            const bsTab = window.Tab.getOrCreateInstance(tabEl);

            this.registerCleanup(() => {
                bsTab.dispose();
            });
        }
    }
}

registry.category("public.interactions").add("portal.bootstrap_tabs", BootstrapTabs);
