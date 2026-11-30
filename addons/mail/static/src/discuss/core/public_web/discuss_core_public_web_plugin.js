import { proxy } from "@odoo/owl";

import { registry } from "@web/core/registry";

export class DiscussCorePublicWeb {
    /**
     * @param {import("@web/env").OdooEnv} env
     * @param {import("services").ServiceFactories} services
     */
    constructor(env, services) {
        this.env = env;
        this.store = services["mail.store"];
        this.busService = services.bus_service;
        this.busService.subscribe("discuss.channel/joined", async (payload, { id }) => {
            // Notifications of the new channel sent after this one, such as the join
            // message, must not be missed.
            this.busService.forceUpdateChannels({ fromId: id });
            const { store_data, channel_id } = payload;
            this.store.insert(store_data);
            await this.store.fetchChannel(channel_id);
        });
        window.navigator.serviceWorker?.addEventListener(
            "message",
            async ({ data: { action, data } }) => {
                if (action === "OPEN_CHANNEL") {
                    const channel = await this.store["discuss.channel"].getOrFetch(data.id);
                    channel?.open({ focus: true });
                    if (!data.joinCall || !channel || this.store.rtc.localChannel?.eq(channel)) {
                        return;
                    }
                    if (this.store.rtc.localChannel) {
                        await this.store.rtc.leaveCall();
                    }
                    await this.store.rtc.mediaPermissionsPromise;
                    this.store.rtc.joinCall(channel, {
                        audio: this.store.rtc.microphonePermission === "granted",
                        camera: false,
                    });
                } else if (action === "POST_RTC_LOGS") {
                    const logs = data || {};
                    logs.odooInfo = odoo.info;
                    const string = JSON.stringify(logs);
                    const blob = new Blob([string], { type: "application/json" });
                    const downloadLink = document.createElement("a");
                    const now = luxon.DateTime.now().toFormat("yyyy-LL-dd_HH-mm");
                    downloadLink.download = `RtcLogs_${now}.json`;
                    const url = URL.createObjectURL(blob);
                    downloadLink.href = url;
                    downloadLink.click();
                    URL.revokeObjectURL(url);
                }
            }
        );
    }
}

export const discussCorePublicWeb = {
    dependencies: ["bus_service", "discuss.rtc", "mail.store"],
    /**
     * @param {import("@web/env").OdooEnv} env
     * @param {import("services").ServiceFactories} services
     */
    start(env, services) {
        return proxy(new DiscussCorePublicWeb(env, services));
    },
};

registry.category("services").add("discuss.core.public.web", discussCorePublicWeb);
