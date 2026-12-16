import { MessagePinDialog } from "@mail/core/common/message_pin_dialog";
import { fields, Record } from "@mail/model/export";
import { compareDatetime, nearestGreaterThanOrEqual } from "@mail/utils/common/misc";

import { _t } from "@web/core/l10n/translation";
import { formatList } from "@web/core/l10n/utils";
import { rpc } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { imageUrl } from "@web/core/utils/urls";

const commandRegistry = registry.category("discuss.channel_commands");
const { DateTime } = luxon;

/** @import { AwaitChatHubInit } from "@mail/core/common/chat_hub_model" */
/** @typedef {import("@mail/discuss/call/common/rtc_service").ContextOptions} ContextOptions */

export class DiscussChannel extends Record {
    static _name = "discuss.channel";
    static _inherits = { "mail.thread": "thread" };

    static preinsert() {
        /** @type {import("models").DiscussChannel} */
        const channel = super.preinsert(...arguments);
        // Create the thread first, as the thread fields of the payload are written to it.
        channel.thread ??= { id: channel.id, model: "discuss.channel" };
        return channel;
    }

    setup() {
        super.setup(...arguments);
        this.onEnter(
            () => [this.chatWindow],
            () => {
                if (this.self_member_id && !this.self_member_id.is_pinned) {
                    this.self_member_id.unpin_dt = false;
                    this.pinRpc({ pinned: true });
                }
                return () => this._onDeleteChatWindow();
            }
        );
        this.onChange(
            () => [this.parent_channel_id],
            (parent_channel_id) => {
                if (!parent_channel_id) {
                    this.delete();
                }
            },
            { immediate: true, initialRun: false }
        );
        this.onChange(
            () => [this.self_member_id],
            () => this.onPinStateUpdated(),
            { immediate: true, initialRun: false }
        );
        // Handles subscriptions for non-members. Subscriptions for channels
        // that the user is a member of are handled by
        // `ir_websocket@_build_bus_channel_list`.
        this.onChange(
            () => {
                const shouldSubscribe =
                    !this.isTransient && !this.self_member_id && this.shouldSubscribeToBusChannel;
                return [shouldSubscribe ? this.busChannel : undefined];
            },
            function subscribeToBusChannel(busChannel) {
                if (busChannel) {
                    this.store.bus.addChannel(busChannel);
                    return () => this.store.bus.deleteChannel(busChannel);
                }
            }
        );
        let lastSubscription = "not_member";
        this.onChange(
            () => [this.memberBusSubscription],
            function onChangeMemberBusSubscription(subscription) {
                const wasMember = lastSubscription !== "not_member";
                lastSubscription = subscription;
                if (
                    subscription === "member_after_start" ||
                    (wasMember && subscription === "not_member")
                ) {
                    this.store.bus.forceUpdateChannels();
                }
            },
            { immediate: true }
        );
        this.onChange(
            () => [this.isDisplayed, this.self_member_id],
            function onChangeIsDisplayed(isDisplayed, selfMember) {
                if (!selfMember || isDisplayed) {
                    return;
                }
                selfMember.new_message_separator_ui = selfMember.new_message_separator;
                this.markedAsUnread = false;
            },
            { immediate: true }
        );
        this.onChange(
            () => [this.open_chat_window],
            function onChangeOpenChatWindow(openChatWindow) {
                if (openChatWindow) {
                    this.open_chat_window = undefined;
                    this.openChatWindow({ focus: true, highlight: this.chatWindow?.isOpen });
                }
            },
            { immediate: true }
        );
        this.onChange(
            () => [this.id],
            function onChangeId() {
                if (!this.store.bus.isActive() && !this.isTransient) {
                    this.store.bus.start();
                }
            },
            { immediate: true }
        );
    }

    /**
     * Retrieve an existing channel from the store or fetch it if missing.
     *
     * @param {number} channel_id
     * @return {Promise<DiscussChannel>}
     */
    static getOrFetch(channel_id, { with_last_message = false } = {}) {
        const channel = this.store["discuss.channel"].get(channel_id);
        if (channel?.fetchChannelInfoState === "fetched" || channel_id < 0) {
            return Promise.resolve(channel);
        }
        const fetchChannelInfoPromise = this.store.fetchChannelPromiseByChannelId.get(channel_id);
        if (fetchChannelInfoPromise) {
            return fetchChannelInfoPromise;
        }
        const { promise, reject: rejectFetch, resolve: resolveFetch } = Promise.withResolvers();
        this.store.fetchChannelPromiseByChannelId.set(channel_id, promise);
        this.store.fetchChannel(channel_id, { with_last_message }).then(
            () => {
                this.store.fetchChannelPromiseByChannelId.delete(channel_id);
                const channel = this.store["discuss.channel"].get(channel_id);
                if (channel?.exists()) {
                    channel.fetchChannelInfoState = "fetched";
                    resolveFetch(channel);
                } else {
                    resolveFetch();
                }
            },
            () => {
                this.store.fetchChannelPromiseByChannelId.delete(channel_id);
                const channel = this.store["discuss.channel"].get(channel_id);
                if (channel?.exists()) {
                    rejectFetch(channel);
                } else {
                    rejectFetch();
                }
            }
        );
        return promise;
    }

    /** Equivalent to DiscussChannel._allow_invite_by_email */
    get allow_invite_by_email() {
        return (
            this.channel_type === "group" ||
            this.channel_type == "chat" ||
            (this.channel_type === "channel" && !this.group_public_id)
        );
    }
    get allowDescriptionTypes() {
        return ["channel", "group"];
    }
    get allowDescription() {
        return this.allowDescriptionTypes.includes(this.channel_type);
    }
    get allowEditDescription() {
        return this.thread.is_editable && !this.isReadonlyForSelf;
    }
    get allowedToLeaveChannelTypes() {
        return ["channel", "group"];
    }
    get isAllowedToLeave() {
        return (
            this.store.self_user &&
            this.self_member_id &&
            this.allowedToLeaveChannelTypes.includes(this.channel_type) &&
            this.group_ids.length === 0
        );
    }
    get allowedToRenameChannelTypes() {
        return ["channel", "group"];
    }
    get isAllowedToRename() {
        return (
            this.allowedToRenameChannelTypes.includes(this.channel_type) &&
            this.thread.is_editable &&
            !this.isReadonlyForSelf
        );
    }

    get isMeetingOrMeetingChild() {
        return [this.default_display_mode, this.parent_channel_id?.default_display_mode].includes(
            "video_full_screen"
        );
    }
    get areAllMembersLoaded() {
        return this.member_count === this.channel_member_ids.length;
    }
    /** @type {string} */
    avatar_128_access_token;
    /** @type {string} */
    avatar_cache_key;
    get hasCorrespondentAvatar() {
        return (
            !["channel", "group"].includes(this.channel_type) &&
            (!this.avatar_cache_key || this.avatar_cache_key === "no-avatar") &&
            Boolean(this.correspondent)
        );
    }
    get memberBusSubscription() {
        const member = this.self_member_id;
        if (!member) {
            return "not_member";
        }
        const { startedAt } = this.store.bus;
        return member.memberSince >= startedAt ? "member_after_start" : "member_before_start";
    }
    get avatarUrl() {
        if (!this.hasCorrespondentAvatar) {
            const accessTokenParam = {};
            if (this.store.self_user?.share !== false) {
                accessTokenParam.access_token = this.avatar_128_access_token;
            }
            return imageUrl("discuss.channel", this.id, "avatar_128", {
                ...accessTokenParam,
                unique: this.avatar_cache_key,
            });
        }
        return this.correspondent?.avatarUrl;
    }
    /** @type {"video_full_screen"|undefined} */
    default_display_mode;
    get typesAllowingCalls() {
        return ["chat", "channel", "group"];
    }
    get allowCalls() {
        return (
            !this.isTransient &&
            this.typesAllowingCalls.includes(this.channel_type) &&
            !this.correspondent?.persona.eq(this.store.odoobot) &&
            !this.is_readonly
        );
    }
    canHide = this.computed(() => this._computeCanHide());
    _computeCanHide() {
        return Boolean(this.self_member_id?.is_pinned);
    }
    channel_member_ids = fields.Many("discuss.channel.member", { inverse: "channel_id" });
    sortedChannelMembers = this.computedShallowEqual(() =>
        [...this.channel_member_ids].sort((m1, m2) => m1.id - m2.id)
    );
    channel_name_member_ids = fields.Many("discuss.channel.member");
    /** @type {"chat"|"channel"|"group"|"livechat"|"whatsapp"|"ai_chat"} */
    channel_type;
    /** ⚠️ {@link AwaitChatHubInit} */
    chatWindow = fields.One("ChatWindow", { inverse: "channel" });
    get channelNotifications() {
        return (
            this.self_member_id?.custom_notifications ||
            this.store.self_user?.res_users_settings_id?.channelNotifications
        );
    }
    get chatChannelTypes() {
        return ["chat", "group"];
    }
    /** @returns {import("models").ChannelMember} */
    correspondent = this.computed(() => this.computeCorrespondent());
    correspondentCountry = this.computed(
        () => this.correspondent?.persona?.country_id ?? this.country_id
    );
    /** @returns {import("models").ChannelMember} */
    computeCorrespondent() {
        if (["channel", "group"].includes(this.channel_type)) {
            return undefined;
        }
        const correspondents = this.correspondents;
        if (correspondents.length === 1) {
            // 2 members chat.
            return correspondents[0];
        }
        if (
            correspondents.length === 0 &&
            this.channel_member_ids.length === 1 &&
            !this.hasMissingMember
        ) {
            // Self-chat.
            return this.channel_member_ids[0] ?? [];
        }
        return undefined;
    }
    correspondents = this.computed(() => this.computedCorrespondents);
    /** @returns {import("models").ChannelMember[]} */
    get computedCorrespondents() {
        return this.channel_member_ids.filter(({ persona }) => persona?.notEq(this.store.self));
    }
    get createDateSimple() {
        // so that AM/PM are properly wrapped
        return this.create_date?.toLocaleString(DateTime.TIME_SIMPLE).replace(" ", " ");
    }
    discuss_category_id = fields.One("discuss.category", {
        inverse: "channel_ids",
    });
    displayName = this.computed(() => this.computedDisplayName);
    get computedDisplayName() {
        if (this.channel_type === "chat" && this.correspondent) {
            return this.correspondent.name;
        }
        if (this.channel_name_member_ids.length && !this.name) {
            const nameParts = [...this.channel_name_member_ids]
                .sort((m1, m2) => m1.id - m2.id)
                .slice(0, 3)
                .map((member) => member.name);
            if (this.member_count > 3) {
                const remaining = this.member_count - 3;
                nameParts.push(remaining === 1 ? _t("1 other") : _t("%s others", remaining));
            }
            return formatList(nameParts);
        }
        return this.name;
    }
    draftPreview = this.localStorage("");
    create_date = fields.Datetime();
    create_uid = fields.One("res.users");
    /** @type {"not_fetched"|"pending"|"fetched"} */
    fetchMembersState = "not_fetched";
    /** @type {"not_fetched"|"fetching"|"fetched"} */
    fetchChannelInfoState = "not_fetched";
    from_message_id = fields.One("mail.message", { inverse: "linkedSubChannel" });
    group_ids = fields.Many("res.groups");
    has_meeting_today = false;
    get memberListTypes() {
        return ["channel", "group"];
    }
    get hasMemberList() {
        return this.memberListTypes.includes(this.channel_type);
    }
    /** @type boolean */
    is_readonly;
    /**
     * Whether this can restore channel in chat hub on UI.
     * Normally users can't fetch such channel conversations anyway, but there's an exception with the admin.
     * We restrict open of chat to prevent several issues like the contraint of max 2 members in a "chat".
     */
    get canRestoreInChatHub() {
        return this.channel_type !== "chat" || this.self_member_id;
    }
    get isHideUntilNewMessageSupported() {
        return Boolean(this.self_member_id);
    }
    last_interest_dt = fields.Datetime();
    last_message_fetched = false;
    meeting_start_dt = fields.Datetime();
    meeting_stop_dt = fields.Datetime();
    lastInterestDt = this.computed(() =>
        compareDatetime(this.self_member_id?.last_interest_dt, this.last_interest_dt) > 0
            ? this.self_member_id?.last_interest_dt
            : this.last_interest_dt
    );
    markedAsUnread = false;
    onlineMembers = this.computedShallowEqual(() =>
        this.channel_member_ids
            .filter((member) => ["online", "away", "busy"].includes(member.imStatusUI))
            .sort((m1, m2) => this.store.sortMembers(m1, m2))
    );
    get hasAttachmentPanel() {
        return true;
    }
    /**
     * Retrieve the first message of the channel at or after `from_message_id`
     * (the unread separator by default). The result is always a message the
     * thread renders, as every caller needs its element, so a hidden
     * notification is skipped.
     */
    getFirstNewerMessage({ from_message_id = this.self_member_id?.new_message_separator_ui } = {}) {
        if (!this.self_member_id) {
            return null;
        }
        // a transient message is local to the session, so it is never the first unread one
        const messages = this.messages.filter((m) => !m.isNotification && !m.is_transient);
        const separator = from_message_id;
        if (separator === 0 && !this.loadOlder) {
            return messages[0];
        }
        if (!separator || messages.length === 0 || messages.at(-1).id < separator) {
            return null;
        }
        // try to find a perfect match according to the member's separator
        let message = this.store["mail.message"].get({ id: separator });
        if (
            !message ||
            message.is_transient ||
            this.notEq(message.channel_id) ||
            message.notificationHidden
        ) {
            message = nearestGreaterThanOrEqual(messages, separator, (msg) => msg.id);
        }
        return message;
    }
    firstUnreadMessage = this.computed(() => this.getFirstNewerMessage());
    hasDraft = this.computed(() => Boolean(this.draftPreview));
    hasOtherMembersTyping = this.computed(() => {
        if (this.self_member_id?.mute_until_dt) {
            return false;
        }
        return this.otherTypingMembers.length > 0;
    });
    hasSeenFeature = this.computed(() =>
        this.store.channel_types_with_seen_infos.includes(this.channel_type)
    );
    /** @type {number} */
    id;
    get importantCounter() {
        if (
            this.isChatChannel &&
            this.self_member_id?.message_unread_counter_ui &&
            (this.channel_type !== "group" || !this.self_member_id?.mute_until_dt)
        ) {
            return this.self_member_id.message_unread_counter_ui;
        }
        if (this.channel_type === "channel") {
            if (this.channelNotifications === "no_notif") {
                return 0;
            }
            if (
                this.channelNotifications === "all" &&
                this.self_member_id &&
                !this.self_member_id.mute_until_dt
            ) {
                return this.self_member_id.message_unread_counter_ui;
            }
        }
        return this.message_needaction_counter;
    }
    get invitationLink() {
        if (!this.uuid || this.channel_type === "chat") {
            return undefined;
        }
        return `${window.location.origin}/chat/${this.id}/${this.uuid}`;
    }
    invited_member_ids = fields.Many("discuss.channel.member");
    /** ⚠️ {@link AwaitChatHubInit} */
    isDisplayed = this.computed(() => Boolean(this.storeAsDisplayedChannels));
    isDraftOrSending = this.computed(
        () => this.hasDraft || Boolean(this.thread?.messages.at(-1)?.isPending)
    );
    isLocallyPinned = false;
    lastMessageSeenByAllId = this.computed(() => {
        if (!this.hasSeenFeature) {
            return;
        }
        return this.channel_member_ids.reduce((lastMessageSeenByAllId, member) => {
            if (member.notEq(this.self_member_id) && member.seen_message_id) {
                return lastMessageSeenByAllId
                    ? Math.min(lastMessageSeenByAllId, member.seen_message_id.id)
                    : member.seen_message_id.id;
            } else {
                return lastMessageSeenByAllId;
            }
        }, undefined);
    });
    lastSelfMessageSeenByEveryone = this.computed(() => {
        if (!this.lastMessageSeenByAllId) {
            return false;
        }
        let res;
        // starts from most recent persistent messages to find early
        for (let i = this.persistentMessages.length - 1; i >= 0; i--) {
            const message = this.persistentMessages[i];
            if (
                !message.isSelfAuthored ||
                message.isNotification ||
                message.id > this.lastMessageSeenByAllId
            ) {
                continue;
            }
            res = message;
            break;
        }
        return res;
    });
    /**
     * To be overridden.
     * The purpose is to exclude technical channel_member_ids like bots and avoid
     * "wrong" seen message indicator
     * @returns {import("models").ChannelMember[]}
     */
    get membersThatCanSeen() {
        return this.sortedChannelMembers;
    }
    /** @type {Number|undefined} */
    member_count;
    /** @type {string|undefined} combination of members frozen at the creation of a chat */
    member_indices;
    /** Whether a member of the frozen combination of a chat is gone from the store. */
    get hasMissingMember() {
        return (this.member_indices?.split(",").length ?? 0) > this.channel_member_ids.length;
    }
    /** @type {number} number of messages in a sub-channel */
    message_count;
    /** @type {string} */
    name;
    threadCreationMessages = fields.Many("mail.message", {
        inverse: "channelAsThreadCreationNotification",
    });
    hasThreadCreationNotification = this.computed(() => this.threadCreationMessages.length);
    /** ⚠️ {@link AwaitChatHubInit} */
    get shouldSubscribeToBusChannel() {
        return (
            this.chatWindow?.isOpen ||
            (this.hasThreadCreationNotification && this.parent_channel_id)
        );
    }
    get isChatChannel() {
        return this.chatChannelTypes.includes(this.channel_type);
    }
    get isUnread() {
        return Boolean(this.self_member_id?.message_unread_counter_ui || this.markedAsUnread);
    }
    otherTypingMembers = this.computedShallowEqual(() =>
        this.typingMembers.filter((member) => !member.persona?.eq(this.store.self))
    );
    offlineMembers = this.computedShallowEqual(() =>
        this.channel_member_ids
            .filter((member) => member.imStatusUI === "offline")
            .sort((m1, m2) => this.store.sortMembers(m1, m2))
    );
    /** @type {true|undefined} */
    open_chat_window;
    parent_channel_id = fields.One("discuss.channel", { inverse: "sub_channel_ids" });
    /** @type {"loaded"|"loading"|"error"|undefined} */
    pinnedMessagesState = undefined;
    get showCorrespondentCountry() {
        return false;
    }
    get showImStatus() {
        return this.channel_type === "chat" && this.correspondent;
    }
    get correspondentPartner() {
        return this.correspondent?.partner_id;
    }
    /**
     * @param {Object} [param0={}]
     * @param {boolean} [param0.ignoreTyping=false] Whether the "is typing" should be ignored.
     *   If the condition for showing of thread icon is independent of "is typing", this has no effect.
     */
    showThreadIcon({ ignoreTyping = false } = {}) {
        const showTyping = !ignoreTyping && this.channel.hasOtherMembersTyping;
        return (
            (this.channel.channel_type === "chat" &&
                (this.channel.correspondent?.imStatusUI || showTyping)) ||
            (this.channel.channel_type === "channel" && !this.channel.group_public_id) ||
            (this.channel.channel_type === "group" && showTyping)
        );
    }
    get showUnreadBanner() {
        return this.self_member_id?.message_unread_counter_ui > 0;
    }
    sub_channel_ids = fields.Many("discuss.channel", { inverse: "parent_channel_id" });
    sortedSubChannels = this.computedShallowEqual(() =>
        [...this.sub_channel_ids].sort(
            (a, b) => compareDatetime(b.lastInterestDt, a.lastInterestDt) || b.id - a.id
        )
    );
    self_member_id = fields.One("discuss.channel.member", { inverse: "channelAsSelf" });
    /** ⚠️ {@link AwaitChatHubInit} */
    storeAsDisplayedChannels = fields.One("Store", {
        compute() {
            return this.computeIsDisplayed() ? this.store : null;
        },
        inverse: "displayedChannels",
    });
    storeAsFavoriteChannels = fields.One("Store", {
        compute() {
            return this.self_member_id?.is_favorite ? this.store : null;
        },
        inverse: "favoriteChannels",
    });
    thread = fields.One("mail.thread", { inverse: "channel" });
    // Start with `not_member` not to trigger a subscription if the user is not a member
    // initially, only when switching from `member_xxx` to `not_member` following a leave.
    typingMembers = fields.Many("discuss.channel.member", { inverse: "channelAsTyping" });
    get unknownMembersCount() {
        return (this.member_count ?? 0) - (this.channel_member_ids.length ?? 0);
    }
    unknownStatusMembers = this.computedShallowEqual(() =>
        this._computeUnknownStatusMembers().sort((m1, m2) => this.store.sortMembers(m1, m2))
    );

    _onDeleteChatWindow() {}

    computeIsDisplayed() {
        // Discuss hides the chat windows, even the open ones.
        return Boolean(this.chatWindow?.isOpen && this.chatWindow.canShow);
    }

    delete() {
        this.chatWindow?.close();
        super.delete(...arguments);
    }

    async copyInvitationLink({ clipboard = navigator.clipboard } = {}) {
        const notification = this.store.notification;
        try {
            await clipboard.writeText(this.invitationLink);
            notification.add(_t("Invitation link copied"), { type: "success" });
        } catch {
            notification.add(_t("Permission denied: invitation link copy failed"), {
                type: "danger",
            });
        }
    }

    async executeCommand(command, body = "") {
        await command.onExecute?.(this);
        if (command.methodName) {
            await this.store.orm.call("discuss.channel", command.methodName, [[this.id]], { body });
        }
    }

    /** The commands that can be typed in the composer of this channel. */
    getCommands() {
        return commandRegistry
            .getEntries()
            .map(([name, command]) => ({
                condition: command.condition,
                help: command.help,
                name,
            }))
            .filter(
                ({ condition }) => !condition || condition({ store: this.store, channel: this })
            );
    }

    /**
     * Fetches what the discuss app shows for the channel before the app is mounted, in two
     * parallel requests. The channel and its members come with the store initialization, so the
     * header and the sidebar don't wait for the messages, which take longer to build. The
     * messages around the unread separator come in the second request: the separator is not
     * known yet, so the server centers the messages on it.
     *
     * @param {number} channelId
     */
    static async fetchForDiscussApp(channelId) {
        const channelPromise = Promise.all([
            this.getOrFetch(channelId),
            this.store.fetchStoreData("/discuss/channel/members", { channel_id: channelId }),
        ]);
        // Let the other `initialize` overrides add their data, then send it and the messages in
        // two requests.
        await Promise.resolve();
        const sendNow = () => {
            this.store._fetchStoreDataDebounced.cancel();
            this.store._flushFetchStoreData();
        };
        sendNow();
        const messagesPromise = this.store.fetchStoreData(
            "/discuss/channel/messages",
            {
                channel_id: channelId,
                around_unread: true,
                fetch_params: { limit: this.store.FETCH_LIMIT * 2 },
            },
            { readonly: false, requestData: true }
        );
        sendNow();
        // Handled by the thread load below, unless the channel can't be loaded.
        messagesPromise.catch(() => {});
        let channel;
        try {
            [channel] = await channelPromise;
        } catch {
            // Silent: the app fetches its data on mount.
            return;
        }
        if (!channel) {
            return;
        }
        channel.fetchMembersState = "fetched";
        // The page is split on the separator the server read, which differs from this one if the
        // channel is read elsewhere in the meantime. The thread is loading until the messages
        // arrive: the load done on mount waits for this one instead of fetching again. The
        // messages are shown after the next frame, else the first render of the app could wait
        // for them.
        channel.thread.prefetchedMessagesData = messagesPromise.then(async (data) => {
            await new Promise((resolve) => requestAnimationFrame(() => setTimeout(resolve)));
            return data;
        });
        try {
            await channel.thread.loadAround({
                messageId: channel.self_member_id?.new_message_separator,
            });
        } finally {
            channel.thread.prefetchedMessagesData = undefined;
        }
    }

    async fetchChannelMembers() {
        if (this.fetchMembersState === "pending") {
            return;
        }
        const previousState = this.fetchMembersState;
        this.fetchMembersState = "pending";
        const known_member_ids = this.channel_member_ids.map((channelMember) => channelMember.id);
        try {
            await this.store.fetchStoreData("/discuss/channel/members", {
                channel_id: this.id,
                known_member_ids: known_member_ids,
            });
        } catch (e) {
            this.fetchMembersState = previousState;
            throw e;
        }
        this.fetchMembersState = "fetched";
    }

    /* @param {string} searchTerm */
    async searchChannelMembers(searchTerm) {
        const known_member_ids = this.channel_member_ids.map((channelMember) => channelMember.id);
        await this.store.fetchStoreData("/discuss/channel/members", {
            channel_id: this.id,
            known_member_ids,
            search_term: searchTerm,
        });
    }

    async fetchPinnedMessages() {
        if (["loaded", "loading"].includes(this.pinnedMessagesState)) {
            return;
        }
        this.pinnedMessagesState = "loading";
        try {
            await this.thread.fetchPinnedMessages();
        } catch (e) {
            this.pinnedMessagesState = "error";
            throw e;
        }
        this.pinnedMessagesState = "loaded";
    }

    async fetchMoreAttachments(limit = 30) {
        if (this.isLoadingAttachments || this.areAttachmentsLoaded) {
            return;
        }
        this.isLoadingAttachments = true;
        try {
            const data = await rpc("/discuss/channel/attachments", {
                before: Math.min(...this.attachments.map(({ id }) => id)),
                channel_id: this.id,
                limit,
            });
            this.store.insert(data.store_data);
            if (data.count < limit) {
                this.areAttachmentsLoaded = true;
            }
        } finally {
            this.isLoadingAttachments = false;
        }
    }

    async leaveChannel() {
        if (this.channel_type === "channel" && this.create_uid?.eq(this.store.self_user)) {
            await this.askLeaveConfirmation(
                _t("You are the administrator of this channel. Are you sure you want to leave?")
            );
        }
        if (this.channel_type === "group") {
            await this.askLeaveConfirmation(
                _t(
                    "You are about to leave this group conversation and will no longer have access to it unless you are invited again. Are you sure you want to continue?"
                )
            );
        }
        await this.leaveChannelProcess();
    }

    async leaveChannelProcess() {
        if (this.exists()) {
            await this.leaveChannelRpc();
        }
    }

    async leaveChannelRpc() {
        await this.store.orm.silent.call("discuss.channel", "action_unfollow", [this.id]);
    }

    /**
     * @param {import("models").Message} message
     * @param {ContextOptions} [options]
     */
    messagePin(message, options) {
        this.store.dialog.add(MessagePinDialog, { message }, { rootRef: options?.rootRef });
    }

    /**
     * @param {import("models").Message} message
     * @param {ContextOptions} [options]
     */
    messageUnpin(message, options) {
        this.store.dialog.add(
            MessagePinDialog,
            { message, isUnpin: true },
            { rootRef: options?.rootRef }
        );
    }

    /** @param {string} data base64 representation of the binary */
    async notifyAvatarToServer(data) {
        await rpc("/discuss/channel/update_avatar", { channel_id: this.id, data });
    }

    /** @param {import("models").Message} message */
    shouldNotifyMessageToUser(message) {
        return !this.self_member_id?.mute_until_dt;
    }

    /** @param {import("models").Message} message */
    async notifyMessageToUser(message) {
        if (this.shouldNotifyMessageToUser(message)) {
            this.store.env.services["mail.out_of_focus"].notify(message, this.thread);
        }
    }

    onPinStateUpdated() {}

    /** @param {import("models").Message} message */
    onNewSelfMessage(message) {
        if (!this.self_member_id || message.id < this.self_member_id.seen_message_id?.id) {
            return;
        }
        this.self_member_id.seen_message_id = message;
        this.self_member_id.new_message_separator = message.id + 1;
        this.self_member_id.new_message_separator_ui = this.self_member_id.new_message_separator;
        this.markedAsUnread = false;
    }

    joinRpc() {
        const params = { channel_id: this.id };
        if (this.store.self_user) {
            params.user_ids = [this.store.self_user.id];
        } else {
            params.guest_ids = [this.store.self_guest.id];
        }
        return this.store.fetchStoreData("/discuss/channel/add_members", params);
    }

    /** @returns {boolean} true if the channel was opened, false otherwise */
    openChannel() {
        if (this.self_member_id && !this.self_member_id.is_pinned && !this.parent_channel_id) {
            this.self_member_id.unpin_dt = false;
            this.pinRpc({ pinned: true });
        }
        return this._openChannel();
    }

    _openChannel() {
        return false;
    }

    pinRpc({ pinned = true } = {}) {
        return this.store.fetchStoreData("/discuss/channel/pin", { channel_id: this.id, pinned });
    }

    /** @param {string} name */
    async rename(name) {
        const newName = name.trim();
        if (
            this.isAllowedToRename &&
            newName !== this.displayName &&
            (newName || this.channel_type === "group")
        ) {
            this.name = newName;
            await this.store.orm.call("discuss.channel", "channel_rename", [[this.id]], {
                name: newName,
            });
        }
    }

    /**
     * @param {Object} param0
     * @param {boolean} [param0.notify=true]
     * @param {Map<import("models").DiscussChannel, function[]>} [param0.undos]
     */
    async unpinChannel({ notify = true, undos = new Map() } = {}) {
        undos.set(this, []);
        this.store.has_hidden_channels = true;
        // Unpin sub-channels first to prevent onPinStateUpdated of parent from removing
        // isLocallyPinned from them before their values are saved for undo.
        for (const subThread of this.sub_channel_ids) {
            subThread.channel.unpinChannel({ notify: false, undos });
        }
        await this._unpinRegisterUndos(undos.get(this));
        if (!this.exists()) {
            this.store.notification.add(_t("The conversation was deleted."));
            return;
        }
        await this._unpinExecute();
        if (!this.exists()) {
            this.store.notification.add(_t("The conversation was deleted."));
            return;
        }
        this.isLocallyPinned = false;
        if (!notify) {
            return;
        }
        const closeFn = this.store.notification.add(
            this.isHideUntilNewMessageSupported
                ? _t("Conversation hidden until new messages arrive.")
                : _t("Conversation hidden."),
            {
                buttons: [
                    {
                        name: _t("Undo"),
                        onClick: () => {
                            for (const channel of [...undos.keys()].reverse()) {
                                if (channel.exists()) {
                                    for (const fn of undos.get(channel)) {
                                        fn();
                                    }
                                } else {
                                    this.store.notification.add(
                                        _t("Cannot undo; the conversation was deleted."),
                                        { type: "danger" }
                                    );
                                }
                            }
                            closeFn();
                        },
                    },
                ],
                type: "success",
            }
        );
    }

    async _unpinExecute() {
        this.chatWindow?.close();
        if (this.self_member_id?.is_pinned) {
            await this.pinRpc({ pinned: false });
        }
    }
    /** @param {function[]} undos */
    async _unpinRegisterUndos(undos) {
        if (this.self_member_id?.is_pinned) {
            undos.push(() => {
                if (this.self_member_id) {
                    this.self_member_id.unpin_dt = false;
                }
                this.pinRpc({ pinned: true });
            });
        }
        await this.store.chatHub.initPromise;
        if (this.chatWindow) {
            const chatWindowOptions = {
                bypassCompact: this.chatWindow.bypassCompact,
                fromMessagingMenu: this.chatWindow.fromMessagingMenu,
            };
            undos.push(() => this.openChatWindow(chatWindowOptions));
        }
    }
    get selfHasAdminRights() {
        return (
            ["owner", "admin"].includes(this.self_member_id?.channel_role) ||
            this.store.self_user?.is_admin
        );
    }
    get isReadonlyForSelf() {
        return this.is_readonly && !this.selfHasAdminRights;
    }

    /** @returns {import("models").ChannelMember[]} */
    _computeUnknownStatusMembers() {
        return this.channel_member_ids.filter((member) => member.imStatusUI === undefined);
    }
    get composerHidden() {
        return this.isReadonlyForSelf;
    }
    get composerHiddenText() {
        return _t("This channel is read-only.");
    }
    get canCreateSubChannels() {
        const targetChannel = this.parent_channel_id || this;
        return (
            this.store.self_user?.share === false &&
            targetChannel.hasSubChannelFeature &&
            !targetChannel.isReadonlyForSelf
        );
    }
}

DiscussChannel.register();
