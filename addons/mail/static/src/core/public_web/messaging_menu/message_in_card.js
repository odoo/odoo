import { ActionList } from "@mail/core/common/action_list";
import { Message } from "@mail/core/common/message";
import { useMessageActions } from "@mail/core/common/message_actions";
import { Priority } from "@mail/core/common/priority";
import { IsolatedDropdown } from "@mail/core/public_web/messaging_menu/isolated_dropdown";

import { Component, computed, t, useProps } from "@odoo/owl";

import { useService } from "@web/core/utils/hooks";
import { useSubEnv } from "@web/owl2/utils";

/** Reacting and replying need a thread view, marking as read has its own button. */
const EXCLUDED_ACTIONS = new Set(["mark-as-read", "reaction", "reply-to"]);

export class MessageInCard extends Component {
    static components = { ActionList, IsolatedDropdown, Message, Priority };
    static template = "mail.MessageInCard";

    setup() {
        super.setup();
        this.store = useService("mail.store");
        this.message = useProps.static("message", t.instanceOf(this.store["mail.message"]));
        this.onOpen = useProps.static("onOpen", t.function());
        useSubEnv({ inMessagingMenu: true, messageCard: true });
        this.messageActions = useMessageActions({
            message: () => this.message,
            thread: () => this.message.thread,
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
