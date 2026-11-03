import { mockWorker } from "@odoo/hoot-mock";
import { MockServer } from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";

/**
 * @param {SharedWorker | Worker} worker
 */
function onWorkerConnected(worker) {
    const client = worker._messageChannel.port2;
    client.addEventListener("message", (ev) => {
        if (ev.data.action === "BASE:INIT") {
            // Answer directly: tests may send notifications as soon as the page is
            // started, while the bus only listens to them once initialized.
            const data = { type: "BASE:INITIALIZED" };
            client._target.dispatchEvent(new MessageEvent("message", { data }));
        }
    });
    client.start();
}

patch(MockServer.prototype, {
    start() {
        mockWorker(onWorkerConnected);
        return super.start(...arguments);
    },
});
