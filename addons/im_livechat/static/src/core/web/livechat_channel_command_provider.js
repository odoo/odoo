import { Component, t, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { highlightText } from "@web/core/utils/html";

class LivechatChannelCommand extends Component {
    static template = "im_livechat.LivechatChannelCommand";
    props = useProps({
        channel: t.object(),
        executeCommand: t.function(),
        name: t.string(),
        searchValue: t.string(),
        slots: t.object(),
    });

    highlightedTitle() {
        return highlightText(
            this.props.searchValue,
            this.props.channel.joinLeaveTitle(),
            "fw-bolder text-primary"
        );
    }
}

registry.category("command_provider").add("im_livechat.channel_join_leave", {
    async provide() {
        const store = useService("mail.store");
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
                action: () => {
                    if (c.exists()) {
                        return c.are_you_inside ? c.leave() : c.join();
                    }
                },
                Component: LivechatChannelCommand,
                name: c.joinLeaveTitle(),
                props: { channel: c },
            }));
    },
});
