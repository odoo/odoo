import { StorePlugin } from "@mail/core/common/store_plugin";
import { ActionPanel } from "@mail/discuss/core/common/action_panel";
import { useAncestors } from "@mail/core/common/ancestor_plugin";

import { Component, types, usePlugin, useProps } from "@odoo/owl";

import { rpc } from "@web/core/network/rpc";
import { _t } from "@web/core/l10n/translation";

export class DeleteThreadDialog extends Component {
    static components = { ActionPanel };
    static template = "discuss.DeleteThreadDialog";

    setup() {
        super.setup();
        this.ancestors = useAncestors();
        this.store = usePlugin(StorePlugin);
        this.props = useProps({
            channel: types.instanceOf(this.store["discuss.channel"]),
            close: types.function([types.instanceOf(MouseEvent)]),
        });
    }

    async onConfirmation() {
        let toOpenThread;
        const threadName = this.props.channel.name;
        if (
            this.store.discuss?.thread?.eq(this.props.channel.thread) ||
            this.ancestors.inChatWindow
        ) {
            toOpenThread = this.props.channel.parent_channel_id;
        }
        await rpc("/discuss/channel/sub_channel/delete", {
            sub_channel_id: this.props.channel.id,
        });
        if (toOpenThread?.exists()) {
            toOpenThread.open();
        }
        this.props.close();
        this.store.notification.add(
            _t('Thread "%(thread_name)s" has been deleted', { thread_name: threadName }),
            { type: "info" }
        );
    }
}
