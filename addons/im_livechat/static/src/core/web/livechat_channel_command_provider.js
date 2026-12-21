import { StorePlugin } from "@mail/core/common/store_plugin";
import { Component, t, usePlugin, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";

class LivechatChannelCommand extends Component {
    static template = "im_livechat.LivechatChannelCommand";
    props = useProps({
        executeCommand: t.function(),
        icon: t.string(),
        iconClass: t.string(),
        name: t.string(),
        searchValue: t.string(),
        slots: t.object(),
    });
}

registry.category("command_provider").add("im_livechat.channel_join_leave", {
    async provide() {
        const store = usePlugin(StorePlugin);
        if (!store?.has_access_livechat) {
            return [];
        }
        await store.livechatChannels.fetch();
        const activeChannels = new Set(
            store["im_livechat.channel"].records
                .values()
                .filter((c) => c.channel_ids.length > 0)
                .map((c) => c.id)
        );
        // Show live chat channels with ongoing conversations first
        return [...store["im_livechat.channel"].records.values()]
            .sort((c1, c2) => {
                const c1IsActive = activeChannels.has(c1.id);
                const c2IsActive = activeChannels.has(c2.id);
                if (c1IsActive && !c2IsActive) {
                    return -1;
                }
                if (!c1IsActive && c2IsActive) {
                    return 1;
                }
                return c1.id - c2.id;
            })
            .map((c) => ({
                action: c.are_you_inside ? c.leave.bind(c) : c.join.bind(c),
                Component: LivechatChannelCommand,
                name: c.are_you_inside ? c.leaveTitle : c.joinTitle,
                props: {
                    icon: c.are_you_inside ? "logout" : "login",
                    iconClass: c.are_you_inside ? "text-danger" : "text-success",
                },
            }));
    },
});
