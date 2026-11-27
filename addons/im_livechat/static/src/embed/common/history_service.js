import { getPageHistory, updatePageHistory } from "@im_livechat/embed/common/page_history";
import { rpc } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";

export class HistoryService {
    constructor(env, services) {
        /** @type {ReturnType<typeof import("@bus/services/bus_plugin").busService.start>} */
        this.busService = services.bus_service;
        /** @type {import("models").Store} */
        this.store = services["mail.store"];
    }

    setup() {
        this.updateHistory();
        this.busService.subscribe("im_livechat.history_command", async (payload) => {
            const channel = await this.store["discuss.channel"].getOrFetch(payload.id);
            if (channel?.channel_type !== "livechat") {
                return;
            }
            rpc("/im_livechat/history", {
                pid: payload.partner_id,
                channel_id: channel.id,
                page_history: getPageHistory(),
            });
        });
    }

    updateHistory() {
        updatePageHistory();
    }
}

export const historyService = {
    dependencies: ["bus_service", "mail.store"],
    start(env, services) {
        const history = new HistoryService(env, services);
        history.setup();
    },
};

registry.category("services").add("im_livechat.history_service", historyService);
