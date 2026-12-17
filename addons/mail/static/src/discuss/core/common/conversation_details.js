import { DiscussAvatar } from "@mail/core/common/discuss_avatar";
import { useAncestors } from "@mail/core/common/ancestor_plugin";
import { ActionPanel, InlinePanelContent } from "@mail/discuss/core/common/action_panel";

import {
    Component,
    computed,
    onMounted,
    signal,
    t,
    useEffect,
    useOnChange,
    useProps,
} from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { useAutoresize } from "@web/core/utils/autoresize";
import { uniqueId } from "@web/core/utils/functions";
import { useService } from "@web/core/utils/hooks";

/**
 * The section last opened from the details of each owner of actions: going back to the details
 * gives it the focus again, @see ConversationDetails.onClickShortcut
 *
 * @type {WeakMap<import("@mail/core/common/action").UseActions, string>}
 */
const lastOpenedSection = new WeakMap();
/** How long the confirmation of a save stays, in milliseconds. */
const SAVED_DELAY = 2000;
const HEADER_SHORTCUTS = ["invite-people", "notification-settings"];
const PANEL_SHORTCUTS = ["member-list", "pinned-messages", "attachments", "show-threads"];

/**
 * A text area that wraps long text and grows with it. Enter or leaving it saves, Escape cancels;
 * the field says so while focused, confirms a save, and explains a refused value.
 */
export class ConversationDetailsField extends Component {
    static template = "mail.ConversationDetailsField";

    setup() {
        super.setup();
        this.props = useProps({
            autofocus: t.boolean().optional(false),
            className: t.string().optional(""),
            label: t.string(),
            multiline: t.boolean().optional(false),
            /** Called once the field is left, whether its value was saved or not. */
            onDone: t.function([]).optional(),
            onValidate: t.function([t.string()]),
            placeholder: t.string().optional(""),
            /** @type {(value: string) => string|undefined} the reason a value is refused */
            validate: t.function([t.string()]).optional(),
            value: t.signal(t.string()),
        });
        this.textareaRef = signal.ref(HTMLTextAreaElement);
        this.messageId = uniqueId("o-mail-ConversationDetailsField-message-");
        this.value = signal("");
        this.error = signal("");
        this.isSaved = signal(false);
        useEffect(() => this.value.set(this.props.value()));
        useAutoresize(this.textareaRef, {
            onResize: (el) => {
                if (this.props.multiline) {
                    // Let the wrapper follow the capped textarea height, not its full content.
                    el.parentElement.style.removeProperty("height");
                }
            },
        });
        useEffect(() => {
            const el = this.textareaRef();
            if (this.props.autofocus && el) {
                el.focus({ preventScroll: true });
                el.setSelectionRange(0, 0);
                el.scrollTop = 0;
            }
        });
        useEffect(() => {
            if (!this.isSaved()) {
                return;
            }
            const timeout = setTimeout(() => this.isSaved.set(false), SAVED_DELAY);
            return () => clearTimeout(timeout);
        });
    }

    /** @returns {boolean} whether the value can be saved, otherwise the reason is shown */
    check() {
        this.error.set(this.props.validate?.(this.value()) ?? "");
        return !this.error();
    }

    async onBlur() {
        const previous = this.props.value();
        try {
            if (this.value().trim() !== previous.trim() && this.check()) {
                await this.props.onValidate(this.value());
                this.isSaved.set(true);
            }
        } finally {
            // Shows the saved value, e.g. trimmed, or the previous one when it was refused.
            this.value.set(this.props.value());
            this.props.onDone?.();
        }
    }

    onFocus() {
        this.isSaved.set(false);
    }

    onInput() {
        this.error.set("");
    }

    /** @param {KeyboardEvent} ev */
    onKeydown(ev) {
        if (ev.isComposing) {
            return;
        }
        if (ev.key === "Escape") {
            // Cancels: the field is left with its saved value.
            ev.stopPropagation();
            this.error.set("");
            this.value.set(this.props.value());
        } else if (ev.key !== "Enter" || (this.props.multiline && ev.shiftKey)) {
            return;
        } else if (!this.check()) {
            // Kept to be corrected: leaving the field instead restores the saved value.
            ev.preventDefault();
            return;
        }
        ev.preventDefault();
        this.textareaRef().blur();
    }
}

/**
 * The details of a conversation: what it is, editable by those allowed to, its quick actions, and
 * the panels about it (members, pinned messages, files...), each opening on top of the details,
 * @see PanelDefinition parent
 */
export class ConversationDetails extends Component {
    static components = {
        ActionPanel,
        ConversationDetailsField,
        DiscussAvatar,
        InlinePanelContent,
    };
    static template = "mail.ConversationDetails";

    setup() {
        super.setup();
        this.store = useService("mail.store");
        this.props = useProps({
            channel: t.instanceOf(this.store["discuss.channel"]),
            close: t.function([]).optional(),
            /** @type {(action) => import("@mail/core/common/action").PanelContainer|undefined} */
            getPanelContainer: t.function([t.object()]).optional(),
            /** The actions whose panel these details list, in their order. */
            childPanelActions: t.function([]),
        });
        this.ancestors = useAncestors();
        this.rootRef = signal.ref(HTMLElement);
        this.uid = uniqueId("o-mail-ConversationDetails-");
        this.inlineSelection = signal(null);
        // Fetched each time the details open, so that the counts on the tabs are fresh enough.
        useOnChange(
            () => [this.props.channel],
            (channel) => channel.fetchDetailsCounts()
        );
        onMounted(() => {
            // Back from a section, which took the focus with it: the focus returns to its row.
            const actions = this.ancestors.threadActions;
            const sectionId = actions && lastOpenedSection.get(actions);
            const activeEl = document.activeElement;
            lastOpenedSection.delete(actions);
            if (
                sectionId &&
                (activeEl === document.body || activeEl?.matches(".o-mail-ActionPanel-title"))
            ) {
                this.rootRef()
                    ?.closest(".o-mail-ActionPanel")
                    ?.querySelector(`[name="${CSS.escape(sectionId)}"]`)
                    ?.focus();
            }
        });
        this.name = computed(() => this.props.channel.displayName || "");
        this.rawDescription = computed(() => this.props.channel.description || "");
        this.description = computed(() => this.rawDescription().trim());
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
        // Only internal users can load pinned messages, @see Thread.fetchPinnedMessages
        const visibleSections = computed(() =>
            this.props
                .childPanelActions()
                .filter(
                    (action) =>
                        action.id !== "pinned-messages" || this.store.self_user?.share === false
                )
        );
        /** Actions shown separately from the inline panels and header shortcuts. */
        this.shortcuts = computed(() =>
            visibleSections().filter(
                (action) =>
                    !PANEL_SHORTCUTS.includes(action.id) && !HEADER_SHORTCUTS.includes(action.id)
            )
        );
        this.headerShortcuts = computed(() =>
            HEADER_SHORTCUTS.map((id) =>
                visibleSections().find((action) => action.id === id)
            ).filter(Boolean)
        );
        this.panelShortcuts = computed(() =>
            PANEL_SHORTCUTS.map((id) =>
                visibleSections().find((action) => action.id === id)
            ).filter(Boolean)
        );
        this.selectedPanelShortcut = computed(() => {
            const selection = this.inlineSelection();
            const shortcuts = this.panelShortcuts();
            if (selection?.channel === this.props.channel) {
                return shortcuts.find((action) => action.id === selection.id);
            }
            if (this.props.channel.channel_type === "chat") {
                return shortcuts.find((action) => action.id === "attachments") ?? shortcuts[0];
            }
            return shortcuts.find((action) => action.id === "member-list");
        });
    }

    /**
     * How many the panel of a tab holds, when known without loading the panel.
     *
     * @param {import("@mail/core/common/action").Action} action
     * @returns {number|undefined}
     */
    tabCount(action) {
        const channel = this.props.channel;
        const count = {
            attachments: channel.attachment_count,
            "member-list": channel.member_count,
            "pinned-messages": channel.pinned_message_count,
            "show-threads": channel.sub_channel_count,
        }[action.id];
        return count || undefined;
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

    /**
     * Opens the panel of a shortcut, or the quick action where its owner shows it, e.g. in a
     * popover on its button.
     *
     * @param {import("@mail/core/common/action").Action} action
     * @param {MouseEvent} ev
     */
    onClickShortcut(action, ev) {
        const actions = this.ancestors.threadActions;
        if (actions) {
            lastOpenedSection.set(actions, action.id);
        }
        if (!action.definition.panel.quick) {
            action.openPanel();
            return;
        }
        const container = this.props.getPanelContainer?.(action);
        action.onSelected(ev, {
            container: container && { ...container, target: ev.currentTarget },
        });
    }

    /** @param {import("@mail/core/common/action").Action} action */
    toggleInlinePanel(action) {
        this.inlineSelection.set({
            channel: this.props.channel,
            id: this.selectedPanelShortcut() === action ? null : action.id,
        });
    }
}
