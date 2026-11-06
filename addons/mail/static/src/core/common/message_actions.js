import { _t } from "@web/core/l10n/translation";
import { download } from "@web/core/network/download";
import { registry } from "@web/core/registry";
import {
    Action,
    ACTION_TAGS,
    IS_ACTION_DEFINITION_SYM,
    useAction,
    UseActions,
} from "@mail/core/common/action";
import { useEmojiPicker } from "@web/core/emoji_picker/emoji_picker";
import { MessageReactionMenu } from "@mail/core/common/message_reaction_menu";
import { rpc } from "@web/core/network/rpc";

const { DateTime } = luxon;

export const messageActionsRegistry = registry.category("mail.message/actions");

/** @typedef {import("@odoo/owl").Component} Component */
/** @typedef {import("models").Message} Message */
/** @typedef {import("models").Thread} Thread */
/**
 * @typedef {Object} MessageActionSpecificParams
 * @property {Message} message
 * @property {import("@odoo/owl").Signal<HTMLElement>} [reactionAnchorRef] when set, the anchor element for reactions
 * @property {Thread} [thread] when set, the thread the message is being viewed
 * @property {() => void} [closeMenu] when set, closes the menu of the message that may show the
 *   action, e.g. used by "edit"
 * @property {() => boolean} [messageActive] when set, whether the message is active in its
 *   rendering surface, e.g. used by the quick reactions of "reaction"
 */
/** @typedef {import("@mail/core/common/action").ActionParams<MessageAction, UseMessageActions_Def> & MessageActionSpecificParams} MessageActionParams */
/** @typedef {import("@mail/core/common/action").ActionDefinition<MessageActionParams, MessageAction>} MessageActionDefinition */

/**
 * @param {string} id
 * @param {MessageActionDefinition} definition
 */
export function registerMessageAction(id, definition) {
    messageActionsRegistry.add(id, Object.assign(definition, { [IS_ACTION_DEFINITION_SYM]: true }));
}

registerMessageAction("reaction", {
    condition: ({ message }) => message.canAddReaction,
    icon: "add_reaction",
    name: _t("Add a Reaction"),
    onSelected({ action, reactionAnchorRef, rootRef }) {
        const anchorEl = reactionAnchorRef
            ? reactionAnchorRef()
            : rootRef?.()?.querySelector(`[name="${this.id}"]`);
        return action.reactionPicker.open(() => anchorEl);
    },
    setup: ({ action, message, thread }) =>
        (action.reactionPicker = useEmojiPicker(undefined, {
            onSelect: (emoji) => {
                const reaction = message.reactions.find(
                    ({ content, personas }) =>
                        content === emoji && thread.effectiveSelf.in(personas)
                );
                if (!reaction) {
                    message.react(emoji);
                }
            },
        })),
    sequence: 10,
});
registerMessageAction("reply-to", {
    condition: ({ ancestors, channel, message }) => {
        if (ancestors.inMessagingMenu) {
            return false;
        }
        if (message.canReplyTo) {
            return true;
        }
        return !channel && !message.isEmpty && message.isNote && !message.isSelfAuthored;
    },
    icon: "reply",
    name: _t("Reply"),
    onSelected: ({ ancestors, message, thread }) => {
        const composer = thread.composer;
        if (message.eq(composer.replyToMessage)) {
            composer.replyToMessage = undefined;
            return;
        }
        if (thread.channel) {
            composer.replyToMessage = message;
            return;
        }
        if (!message.isSelfAuthored && !message.thread?.channel && message.author) {
            composer.insertReplyFromNote(message);
        }
        ancestors.inChatter?.toggleComposer("note", { force: true });
        composer.restoredFromFullComposer = false;
        if (!composer.isFocused) {
            composer.autofocus++;
        }
    },
    sequence: ({ message }) => (message.isSelfAuthored ? 55 : 20),
});
registerMessageAction("add-bookmark", {
    condition: ({ message }) =>
        message.canToggleBookmark && !message.isEmpty && !message.is_bookmarked,
    icon: "bookmark",
    name: _t("Bookmark"),
    onSelected: ({ message }) => message.addBookmark(),
    sequence: 80,
});
registerMessageAction("remove-bookmark", {
    condition: ({ message }) => message.canToggleBookmark && message.is_bookmarked,
    icon: "bookmark",
    name: _t("Remove from Bookmarks"),
    onSelected: ({ ancestors, message }) => message.removeBookmark(ancestors),
    sequence: 80,
});
registerMessageAction("mark-as-read", {
    condition: ({ message }) => message.needaction,
    icon: "check",
    name: _t("Mark as Read"),
    onSelected: ({ message }) => message.setDone(),
    sequence: 35,
});
registerMessageAction("mark-as-unread", {
    condition: ({ message }) => message.canMarkAsUnread,
    icon: "visibility_off",
    name: _t("Mark as Unread"),
    onSelected: ({ message }) => message.markAsUnread(),
    sequence: 50,
});
registerMessageAction("reactions", {
    condition: ({ message }) => message.reactions.length,
    icon: "sentiment_satisfied",
    name: _t("View Reactions"),
    onSelected: ({ message, rootRef, store }) => {
        store.env.services.dialog.add(MessageReactionMenu, { message }, { rootRef });
    },
    sequence: 60,
});
registerMessageAction("unfollow", {
    condition: ({ ancestors, message }) =>
        ancestors.inMessagingMenu && message.thread?.selfFollower,
    icon: "person_remove",
    name: _t("Unfollow"),
    onSelected: ({ message }) => message.unfollow(),
    sequence: 110,
});
registerMessageAction("edit", {
    condition: ({ ancestors, message }) => !ancestors.inMessagingMenu && message.editable,
    icon: "edit",
    name: _t("Edit"),
    onSelected: ({ closeMenu, message }) => {
        message.enterEditMode();
        closeMenu?.();
    },
    sequence: ({ message }) => (message.isSelfAuthored ? 20 : 115),
});
registerMessageAction("delete", {
    condition: ({ message }) => message.deletable,
    icon: "delete",
    name: _t("Delete"),
    onSelected: ({ ancestors, message, rootRef }) => message.showDeleteConfirm(rootRef, ancestors),
    sequence: 120,
    tags: ACTION_TAGS.DANGER,
});
registerMessageAction("download_files", {
    condition: ({ message, store }) =>
        message.attachment_ids.length > 1 && store.self_user?.share === false,
    icon: "download",
    name: _t("Download Files"),
    onSelected: ({ message }) =>
        download({
            data: {
                file_ids: message.attachment_ids.map((rec) => rec.id),
                zip_name: `attachments_${DateTime.local().toFormat("HHmmddMMyyyy")}.zip`,
            },
            url: "/mail/attachment/zip",
        }),
    sequence: 55,
});
registerMessageAction("toggle-translation", {
    condition: ({ message }) => message.isTranslatable,
    icon: "translate",
    iconClass: ({ message }) => (message.showTranslation ? "o-mail-Message-translated" : ""),
    name: ({ message }) => (message.showTranslation ? _t("Initial Language") : _t("Translate")),
    onSelected: ({ message }) => {
        message.toggleTranslation().then(() => {
            if (message.translationValue) {
                message.afterToggleTranslation();
            }
        });
    },
    sequence: 100,
});
registerMessageAction("copy-message", {
    condition: ({ message }) => message.canCopyMessageText,
    onSelected: ({ message }) => message.copyMessageText(),
    name: _t("Copy Text"),
    icon: "content_copy",
    sequence: 85,
});
registerMessageAction("copy-link", {
    condition: ({ message, thread }) =>
        message.message_type &&
        message.message_type !== "user_notification" &&
        thread &&
        (!thread.access_token || thread.hasReadAccess),
    icon: "link",
    name: _t("Copy Message Link"),
    onSelected: ({ message }) => message.copyLink(),
    sequence: 90,
});
registerMessageAction("end-poll", {
    condition: ({ message }) =>
        message.poll && !message.poll.end_message_id && message.poll.createdBySelf,
    icon: "oi_view-cohort",
    name: _t("End Poll"),
    onSelected: ({ message }) => rpc("/mail/poll/end", { poll_id: message.poll.id }),
    sequence: 115,
});

/**
 * Message actions only use their params, which the component using them provides explicitly
 * through `useMessageActions`. State that a definition creates in its `setup` (a picker, a
 * service, ...) is stored on the action itself, e.g. `action.reactionPicker`.
 *
 * Fields added here must not reuse a name of `Action` (e.g. `isActive`): a class field shadows
 * the getter of the same name for every message action.
 */
export class MessageAction extends Action {
    /** @type {(() => void)|undefined} @see MessageActionSpecificParams.closeMenu */
    closeMenu;
    /** @type {(() => boolean)|undefined} @see MessageActionSpecificParams.messageActive */
    messageActive;
    /** @type {() => Message} */
    messageFn;
    /** @type {import("@odoo/owl").Signal<HTMLElement>} */
    reactionAnchorRef;
    /** @type {() => Thread} */
    threadFn;
    /**
     * @param {Object} param0
     * @param {() => void} [param0.closeMenu] @see MessageActionSpecificParams.closeMenu
     * @param {() => boolean} [param0.messageActive] @see MessageActionSpecificParams.messageActive
     * @param {Message|() => Message} param0.message
     * @param {import("@odoo/owl").Signal<HTMLElement>} [param0.reactionAnchorRef]
     * @param {Thread|() => Thread} [param0.thread]
     */
    constructor({ closeMenu, message, messageActive, reactionAnchorRef, thread }) {
        super(...arguments);
        this.closeMenu = closeMenu;
        this.messageActive = messageActive;
        this.messageFn = typeof message === "function" ? message : () => message;
        this.reactionAnchorRef = reactionAnchorRef;
        this.threadFn = typeof thread === "function" ? thread : () => thread;
    }

    /** @param {MessageActionParams} params */
    _condition({ message }) {
        if (message.isPending && !["delete", "edit"].includes(this.id)) {
            // only editing and deleting apply to a message that is not posted
            return false;
        }
        return super._condition(...arguments);
    }

    get params() {
        const thread = this.threadFn();
        return Object.assign(super.params, {
            channel: thread?.channel,
            closeMenu: this.closeMenu,
            message: this.messageFn(),
            messageActive: this.messageActive,
            reactionAnchorRef: this.reactionAnchorRef,
            thread,
        });
    }
}

/** @typedef {UseActions<MessageActionParams, MessageAction>} UseMessageActions_Def */
class UseMessageActions extends UseActions {
    ActionClass = MessageAction;
}

/**
 * @param {import("@mail/core/common/action").ActionRootRefParam & {closeMenu?: () => void, message?: Message|() => Message, messageActive?: () => boolean, reactionAnchorRef?: import("@odoo/owl").Signal<HTMLElement>, thread?: Thread|() => Thread}} [params0={}]
 *   `closeMenu`: when set, closes the menu of the message that may show the actions.
 *   `messageActive`: when set, whether the message is active in its rendering surface.
 *   `reactionAnchorRef`: when set, the anchor element for reactions. `thread`: when set, the
 *   thread the message is being viewed.
 * @returns {UseMessageActions_Def}
 */
export function useMessageActions({
    closeMenu,
    message,
    messageActive,
    reactionAnchorRef,
    rootRef,
    thread,
} = {}) {
    return useAction(messageActionsRegistry, UseMessageActions, MessageAction, {
        closeMenu,
        message,
        messageActive,
        reactionAnchorRef,
        rootRef,
        thread,
    });
}
