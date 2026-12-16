import { Action } from "@mail/core/common/action";
import { ActionList } from "@mail/core/common/action_list";
import { useAncestors } from "@mail/core/common/ancestor_plugin";
import { DiscussAvatar } from "@mail/core/common/discuss_avatar";
import { ActionPanel } from "@mail/discuss/core/common/action_panel";
import { ConversationDetailsField } from "@mail/discuss/core/common/conversation_details_field";

import { Component, computed, signal, t, useProps } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";

/**
 * The details of a conversation: what it is, editable by those allowed to, and the panels about it
 * that its action lists, @see PanelDefinition parentActionId. The compact ones open from a button,
 * the others are tabs.
 */
export class ConversationDetails extends Component {
    static components = { ActionList, ActionPanel, ConversationDetailsField, DiscussAvatar };
    static template = "mail.ConversationDetails";

    setup() {
        super.setup();
        this.ancestors = useAncestors();
        this.store = useService("mail.store");
        this.props = useProps({
            /** The action showing these details. */
            action: t.instanceOf(Action),
            channel: t.instanceOf(this.store["discuss.channel"]),
            close: t.function([]).optional(),
        });
        this.name = computed(() => this.props.channel.displayName || "");
        this.description = computed(() => this.props.channel.description || "");
        this.isEditingDescription = signal(false);
        const getListedActions = (isCompact) =>
            this.props.action.actions.actions
                .filter(
                    ({ definition: { panel } }) =>
                        panel?.parentActionId === this.props.action.id &&
                        Boolean(panel.component.compact) === isCompact
                )
                .sort((a1, a2) => a1.sequenceGroup - a2.sequenceGroup);
        this.buttonActions = computed(() => getListedActions(true));
        this.tabActions = computed(() => getListedActions(false));
        /** The action whose tab is open, if any: the members until another one is picked. */
        this.selectedTab = computed(() => {
            const { detailsTabId, hasMemberList } = this.props.channel;
            const defaultTabId = hasMemberList ? "member-list" : "attachments";
            const tabId = detailsTabId === undefined ? defaultTabId : detailsTabId;
            return this.tabActions().find((action) => action.id === tabId);
        });
    }

    /** @param {Action} action whose tab opens, or closes when it is the open one */
    onClickTab(action) {
        this.props.channel.detailsTabId = this.selectedTab() === action ? null : action.id;
    }
}
