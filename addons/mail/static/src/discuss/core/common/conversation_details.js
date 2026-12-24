import { Action } from "@mail/core/common/action";
import { ActionList } from "@mail/core/common/action_list";
import { useAncestors } from "@mail/core/common/ancestor_plugin";
import { DiscussAvatar } from "@mail/core/common/discuss_avatar";
import { ActionPanel, InlinePanelContent } from "@mail/discuss/core/common/action_panel";
import { ConversationDetailsField } from "@mail/discuss/core/common/conversation_details_field";

import { Component, computed, signal, t, useOnChange, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { uniqueId } from "@web/core/utils/functions";
import { useService } from "@web/core/utils/hooks";

/**
 * The details of a conversation: what it is, editable by those allowed to, and the panels about it
 * that its action lists, @see PanelDefinition parentActionId. The compact ones open from a button,
 * the others are tabs.
 */
export class ConversationDetails extends Component {
    static components = {
        ActionList,
        ActionPanel,
        ConversationDetailsField,
        DiscussAvatar,
        InlinePanelContent,
    };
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
        this.uid = uniqueId("o-mail-ConversationDetails-");
        this.name = computed(() => this.props.channel.displayName || "");
        this.description = computed(() => (this.props.channel.description || "").trim());
        this.isEditingDescription = signal(false);
        /** In a chat, the partner talked to: their profile is shown under the name. */
        this.correspondentPartner = computed(() =>
            this.props.channel.channel_type === "chat"
                ? this.props.channel.correspondent?.partner_id
                : undefined
        );
        this.correspondentLocalTime = computed(() =>
            this.store.localTimeIn(this.props.channel.correspondent?.persona?.tz)
        );
        const listedActions = computed(() =>
            this.props.action.actions.getListedActions(this.props.action)
        );
        const isCompact = (action) => Boolean(action.definition.panel.component.compact);
        this.buttonActions = computed(() => listedActions().filter(isCompact));
        this.tabActions = computed(() => listedActions().filter((action) => !isCompact(action)));
        /** Whether there is room to name all the tabs. Otherwise the closed ones show a count. */
        this.areTabsNamed = computed(() => this.tabActions().length < 3);
        /** The action whose tab is open, if any: the members until another one is picked. */
        this.selectedTab = computed(() => {
            const { detailsTabId, hasMemberList } = this.props.channel;
            const defaultTabId = hasMemberList ? "member-list" : "attachments";
            const tabId = detailsTabId === undefined ? defaultTabId : detailsTabId;
            return this.tabActions().find((action) => action.id === tabId);
        });
        // Fetched each time the details open, so that the counts on the tabs are fresh enough.
        useOnChange(
            () => [this.props.channel, this.areTabsNamed()],
            (channel, areTabsNamed) => {
                if (!areTabsNamed) {
                    channel.fetchDetailsCounts();
                }
            }
        );
    }

    /**
     * The compact panels open like in the header of the place showing the details.
     *
     * @type {import("@mail/core/common/action_list").GetPanelContainer}
     */
    getPanelContainer(params) {
        return this.ancestors.inDiscussContent?.getPanelContainer(params);
    }

    /** @param {string} name @returns {string|undefined} */
    validateName(name) {
        // Only groups fall back on the names of their members, @see DiscussChannel.rename
        if (!name.trim() && this.props.channel.channel_type !== "group") {
            return _t("The name can't be empty.");
        }
    }

    onClickDescription() {
        if (this.props.channel.allowEditDescription) {
            this.isEditingDescription.set(true);
        }
    }

    /** @param {KeyboardEvent} ev */
    onKeydownDescription(ev) {
        if (this.props.channel.allowEditDescription && ["Enter", " "].includes(ev.key)) {
            ev.preventDefault();
            this.onClickDescription();
        }
    }

    /** @param {Action} action whose tab opens, or closes when it is the open one */
    onClickTab(action) {
        this.props.channel.detailsTabId = this.selectedTab() === action ? null : action.id;
    }
}
