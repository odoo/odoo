import { Action } from "@mail/core/common/action";
import { ActionPanel } from "@mail/discuss/core/common/action_panel";

import { Component, computed, t, useProps } from "@odoo/owl";

import { useService } from "@web/core/utils/hooks";

export class ConversationDetails extends Component {
    static components = { ActionPanel };
    static template = "mail.ConversationDetails";

    setup() {
        super.setup();
        this.store = useService("mail.store");
        this.props = useProps({
            action: t.instanceOf(Action),
            channel: t.instanceOf(this.store["discuss.channel"]),
            close: t.function([]).optional(),
        });
        this.tabActions = computed(() =>
            this.props.action.actions.actions
                .filter(
                    ({ definition }) => definition.panel?.parentActionId === this.props.action.id
                )
                // Already sorted by sequence, which is kept inside a group.
                .sort((a1, a2) => a1.sequenceGroup - a2.sequenceGroup)
        );
        this.selectedTab = computed(() => {
            const { defaultDetailsTabId, detailsTabId } = this.props.channel;
            const tabId = detailsTabId ?? defaultDetailsTabId;
            const tabActions = this.tabActions();
            return tabActions.find((action) => action.id === tabId) ?? tabActions[0];
        });
    }

    /** @param {Action} action */
    tooltipInfo(action) {
        return JSON.stringify({ name: action.name });
    }
}
