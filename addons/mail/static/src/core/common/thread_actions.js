import { computed } from "@odoo/owl";

import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";

import {
    Action,
    ACTION_TAGS,
    IS_ACTION_DEFINITION_SYM,
    IS_ACTION_GROUP_DESCRIPTION_SYM,
    useAction,
    UseActions,
} from "@mail/core/common/action";
import { useAncestors } from "@mail/core/common/ancestor_plugin";
import { RenameThreadPlugin } from "@mail/core/common/rename_thread_plugin";
import { SearchMessagesPanel } from "@mail/core/common/search_messages_panel";
import { MeetingChat } from "@mail/discuss/call/common/meeting_chat";
import { useMaybePlugin } from "@mail/utils/common/hooks";

export const threadActionsRegistry = registry.category("mail.thread/actions");

/** @typedef {import("@odoo/owl").Component} Component */
/** @typedef {import("models").Thread} Thread */
/**
 * @typedef {Object} ThreadActionSpecificParams
 * @property {import("models").DiscussChannel} channel
 * @property {Thread} thread
 */
/** @typedef {import("@mail/core/common/action").ActionParams<ThreadAction, UseThreadActions_Def> & ThreadActionSpecificParams} ThreadActionParams */
/** @typedef {import("@mail/core/common/action").ActionDefinition<ThreadActionParams, ThreadAction>} ThreadActionDefinition */

/**
 * @param {string} id
 * @param {ThreadActionDefinition} definition
 */
export function registerThreadAction(id, definition) {
    threadActionsRegistry.add(id, Object.assign(definition, { [IS_ACTION_DEFINITION_SYM]: true }));
}

/**
 * @param {import("@mail/core/common/action").ActionGroupId} id
 * @param {import("@mail/core/common/action").ActionGroupDescriptionDefinition} definition
 */
export function describeThreadActionGroup(id, definition) {
    threadActionsRegistry.add(
        id,
        Object.assign(definition, { [IS_ACTION_GROUP_DESCRIPTION_SYM]: true })
    );
}

registerThreadAction("fold-chat-window", {
    availableOffline: true,
    condition: ({ ancestors, owner }) =>
        ancestors.inChatWindow && !owner.isDiscussSidebarChannelActions,
    icon: "remove",
    name: _t("Fold"),
    onSelected: ({ owner }) => owner.toggleFold(),
    sequence: 99,
    sequenceQuick: 20,
});
registerThreadAction("rename-thread", {
    condition: ({ action, channel }) => channel && channel.isAllowedToRename && action.editingName,
    icon: "edit",
    name: _t("Rename Thread"),
    onSelected: ({ action }) => action.editingName.set(true),
    sequence: 30,
    sequenceGroup: 20,
    setup: ({ action }) => (action.editingName = useMaybePlugin(RenameThreadPlugin)?.editingName),
});
registerThreadAction("close", {
    availableOffline: true,
    condition: ({ ancestors, owner }) =>
        ancestors.inChatWindow && !owner.isDiscussSidebarChannelActions,
    icon: "close_small",
    name: _t("Close Chat Window (ESC)"),
    onSelected: ({ owner }) => owner.close(),
    sequence: 100,
    sequenceQuick: 10,
});
registerThreadAction("search-messages", {
    condition: ({ owner, channel }) => channel && !owner.isDiscussSidebarChannelActions,
    hotkey: "f",
    icon: "search",
    name: ({ action }) => (action.isActive ? _t("Close Search") : _t("Search Messages")),
    panel: {
        component: SearchMessagesPanel,
        props: ({ action }) => ({ thread: action.threadSignal }),
    },
    sequence: ({ owner }) => (owner.isDiscussContent ? 1 : 20),
    sequenceGroup: ({ owner }) => (owner.isDiscussContent ? 10 : 20),
});
registerThreadAction("meeting-chat", {
    availableOffline: true,
    badge: ({ thread }) => thread.isUnread,
    badgeIcon: ({ channel }) => !channel.importantCounter && "circle",
    badgeIconClass: ({ channel }) =>
        !channel.importantCounter && "oi-filled o-text-white opacity-75",
    badgeText: ({ channel }) => channel.importantCounter || undefined,
    condition: ({ ancestors }) => ancestors.inMeetingView,
    icon: "forum",
    name: _t("Chat"),
    panel: { component: MeetingChat },
    sequence: 30,
    tags: ({ channel }) => {
        const tags = [];
        if (channel.importantCounter) {
            tags.push(ACTION_TAGS.IMPORTANT_BADGE);
        }
        return tags;
    },
});

export class ThreadAction extends Action {
    /** @type {() => Thread} */
    threadFn;

    /**
     * @param {Object} param0
     * @param {Thread|() => Thread} thread
     */
    constructor({ thread }) {
        super(...arguments);
        this.threadFn = typeof thread === "function" ? thread : () => thread;
        /**
         * The thread and the channel of the owner as stable signals, for the signal props of the
         * panels: a panel stays open while the owner switches to another thread. Each keeps its
         * last value when the owner has none: the panel then closes, but it is still shown while
         * it narrows.
         */
        let lastThread;
        this.threadSignal = computed(() => (lastThread = this.threadFn() ?? lastThread));
        let lastChannel;
        this.channelSignal = computed(
            () => (lastChannel = this.threadFn()?.channel ?? lastChannel)
        );
    }

    get params() {
        const thread = this.threadFn();
        return Object.assign(super.params, { channel: thread?.channel, thread });
    }
}

/** @typedef {UseActions<ThreadActionParams, ThreadAction>} UseThreadActions_Def */
export class UseThreadActions extends UseActions {
    ActionClass = ThreadAction;
}

/**
 * @param {import("@mail/core/common/action").ActionRootRefParam & {thread?: Thread|() => Thread}} [params0={}]
 * @returns {UseThreadActions_Def}
 */
export function useThreadActions({ thread, rootRef } = {}) {
    const actions = useAction(threadActionsRegistry, UseThreadActions, ThreadAction, {
        rootRef,
        thread,
    });
    useAncestors({ threadActions: actions });
    return actions;
}
