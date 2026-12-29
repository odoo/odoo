import { BusPlugin } from "@bus/services/bus_plugin";
import { WORKER_STATE, WorkerPlugin } from "@bus/services/worker_plugin";

import { editComposer } from "@im_livechat/../tests/tours/livechat_tour_utils";

import { whenReady } from "@odoo/owl";

import { patch } from "@web/core/utils/patch";
import { registry } from "@web/core/registry";

registry.category("web_tour.tours").add("website_livechat.lazy_frontend_bus", {
    steps: () => [
        {
            trigger: "body",
            async run() {
                await whenReady();
                const { pluginManager } = odoo.__WOWL_DEBUG__.root.__owl__;
                const bus = pluginManager.getPlugin(BusPlugin);
                if (bus.isActive()) {
                    throw new Error("The bus service should not be started at page load.");
                }
                patch(bus, {
                    start() {
                        document.body.classList.add("o-bus-service-started");
                        return super.start(...arguments);
                    },
                });
                const worker = pluginManager.getPlugin(WorkerPlugin);
                if (worker.state !== WORKER_STATE.UNINITIALIZED) {
                    throw new Error("The worker service should not be started at page load.");
                }
                patch(worker, {
                    ensureWorkerStarted() {
                        document.body.classList.add("o-worker-service-started");
                        return super.ensureWorkerStarted(...arguments);
                    },
                });
            },
        },
        {
            trigger: "body:not(.o-bus-service-started):not(.o-worker-service-started)",
        },
        {
            trigger: ".o-livechat-root:shadow .o-livechat-LivechatButton",
            run: "click",
        },
        editComposer("Hello, I need help!"),
        {
            trigger: "body:not(.o-bus-service-started):not(.o-worker-service-started)",
        },
        {
            trigger: ".o-livechat-root:shadow .o-mail-Composer-html",
            run: "press Enter",
        },
        { trigger: "body.o-bus-service-started.o-worker-service-started" },
    ],
});
