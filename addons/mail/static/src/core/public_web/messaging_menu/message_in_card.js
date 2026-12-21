import { ActionList } from "@mail/core/common/action_list";
import { useAncestors } from "@mail/core/common/ancestor_plugin";
import { Message } from "@mail/core/common/message";
import { useMessageActions } from "@mail/core/common/message_actions";
import { StorePlugin } from "@mail/core/common/store_plugin";
import { IsolatedDropdown } from "@mail/core/public_web/messaging_menu/isolated_dropdown";
import { propStatic, usePropsPlus } from "@mail/utils/common/hooks";

import { Component, computed, t, usePlugin } from "@odoo/owl";

/** Reacting and replying need a thread view, marking as read has its own button. */
const EXCLUDED_ACTIONS = new Set(["mark-as-read", "reaction", "reply-to"]);

export class MessageInCard extends Component {
    static components = { ActionList, IsolatedDropdown, Message };
    static template = "mail.MessageInCard";

    setup() {
        super.setup();
        this.store = usePlugin(StorePlugin);
        this.props = usePropsPlus({
            message: t.instanceOf(this.store["mail.message"]),
            onOpen: propStatic(t.function()),
        });
        useAncestors({ inMessageCardList: true, inMessagingMenu: true });
        this.messageActions = useMessageActions({
            message: () => this.props.message,
            thread: () => this.props.message.thread,
        });
        this.actionsList = computed(() => {
            const { quick, other, group } = this.messageActions.partition;
            return [quick, other, ...group].map((actions) =>
                actions.filter((action) => !EXCLUDED_ACTIONS.has(action.id))
            );
        });
        this.hasActions = computed(() => this.actionsList().some((actions) => actions.length));
    }
}
