import { makeRoot, makeShadow } from "@im_livechat/embed/common/boot_helpers";
import { canLoadLivechat } from "@im_livechat/embed/common/misc";
import { livechatStarted } from "@im_livechat/embed/frontend_loader";
import { LivechatRoot } from "@im_livechat/embed/frontend/livechat_root";
import { StorePlugin } from "@mail/core/common/store_plugin";
import { usePlugin } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useRootCreator } from "@web/core/utils/hooks";

export const livechatBootService = {
    dependencies: ["im_livechat.livechat"],

    /**
     * To be overriden in tests.
     */
    getTarget() {
        return document.body;
    },

    start(env) {
        livechatStarted.resolve();
        if (!canLoadLivechat()) {
            return;
        }
        const target = this.getTarget();
        const rootEl = makeRoot(target);
        const createRoot = useRootCreator();
        const store = usePlugin(StorePlugin);
        makeShadow(rootEl).then((shadow) => {
            store.rtc.rootEl = shadow;
            const root = createRoot(LivechatRoot, {
                env: Object.assign(Object.create(env), {
                    rootId: rootEl.getAttribute("id"),
                }),
            });
            return root.mount(shadow);
        });
    },
};
registry.category("services").add("im_livechat.boot", livechatBootService);
