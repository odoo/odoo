import { expirableStorage } from "@im_livechat/core/common/expirable_storage";
import { StorePlugin } from "@mail/core/common/store_plugin";
import { usePlugin } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { registry } from "@web/core/registry";

export class AutopopupService {
    static STORAGE_KEY = "im_livechat_auto_popup";

    /**
     * @param {import("@web/env").OdooEnv} env
     * @param {{
     * "im_livechat.livechat": import("@im_livechat/embed/common/livechat_service").LivechatService,
     * }} services
     */
    constructor(env, { "im_livechat.livechat": livechatService }) {
        const store = usePlugin(StorePlugin);
        this.store = store;
        this.livechatService = livechatService;
        this.ui = store.ui;

        livechatService.initializedPromise.then(() => {
            browser.setTimeout(async () => {
                await store.chatHub.initPromise;
                if (this.allowAutoPopup) {
                    expirableStorage.setItem(AutopopupService.STORAGE_KEY, true);
                    livechatService.open();
                }
            }, store.livechat_rule?.auto_popup_timer * 1000);
        });
    }

    get allowAutoPopup() {
        return Boolean(
            !expirableStorage.getItem(AutopopupService.STORAGE_KEY) &&
                !this.ui.isSmall() &&
                this.store.livechat_rule?.action === "auto_popup" &&
                this.store.livechat_available &&
                this.store.activeVisitorLivechats.length === 0
        );
    }
}

export const autoPopupService = {
    dependencies: ["im_livechat.livechat"],

    start(env, services) {
        return new AutopopupService(env, services);
    },
};
registry.category("services").add("im_livechat.autopopup", autoPopupService);
