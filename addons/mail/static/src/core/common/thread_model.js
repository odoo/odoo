import { UPLOAD_ERROR } from "@mail/core/common/attachment_model";
import { AND, fields, Record } from "@mail/model/export";
import { generateEmojisOnHtml } from "@mail/utils/common/format";
import { LIST_LOADER_EPOCH, LIST_LOADER_STATUS, ListLoader } from "@mail/utils/common/list_loader";
import { LoadAroundPlugin } from "@mail/utils/common/list_loader_around_plugin";
import { compareDatetime } from "@mail/utils/common/misc";

import { rpc } from "@web/core/network/rpc";
import { _t } from "@web/core/l10n/translation";
import { formatList } from "@web/core/l10n/utils";
import { user } from "@web/core/user";
import { Mutex } from "@web/core/utils/concurrency";

/**
 * @typedef SuggestedRecipient
 * @property {string} email
 * @property {number|false} partner_id
 * @property {string} lang
 * @property {string} reason
 */

/**
 * @typedef {Object} MessageFetchParams
 * @property {number} [after]
 * @property {number} [around]
 * @property {number} [before]
 * @property {number[]} [exclude_ids]
 * @property {number} [limit]
 */

/**
 * @typedef {Object} MessageRouteParams Specific overrides for the RPC route metadata.
 */

export class Thread extends Record {
    static id = AND("model", "id");
    static _name = "mail.thread";

    setup() {
        super.setup(...arguments);
        this.onEnter(
            () => [this.composer],
            (composer) => () => composer.delete()
        );
        this.onEnter(
            () => this.activities,
            (activity) => () => activity.remove()
        );
        this.onEnter(
            () => this.followers,
            (follower) => {
                follower.thread = this;
                return () => follower.delete();
            }
        );
        this.onEnter(
            () => [this.selfFollower],
            (follower) => {
                follower.thread = this;
                return () => follower.delete();
            }
        );
        this.onChange(
            () => [this.close_chat_window],
            function onChangeCloseChatWindow(close_chat_window) {
                if (close_chat_window) {
                    this.close_chat_window = undefined;
                    this.closeChatWindow();
                }
            },
            { immediate: true }
        );
        this.onChange(
            () => [this.isFocusedCounter],
            function onChangeIsFocusedCounter(isFocusedCounter) {
                if (isFocusedCounter < 0) {
                    this.isFocusedCounter = 0;
                }
            },
            { immediate: true }
        );
        this.onChange(
            () => [this.isLoaded],
            function onChangeIsLoaded(isLoaded) {
                if (isLoaded) {
                    this._resolveIsLoaded();
                } else {
                    const { promise, resolve } = Promise.withResolvers();
                    this.isLoadedPromise = promise;
                    // chain the current resolve before overwriting it
                    this.isLoadedPromise.then(this._resolveIsLoaded);
                    this._resolveIsLoaded = resolve;
                }
            },
            { immediate: true }
        );
        this.onChange(
            () => [this.pinned_message_count],
            function onChangePinnedMessageCount(pinnedMessageCount) {
                if (this.pinnedMessagesState !== "loaded" || pinnedMessageCount === undefined) {
                    return;
                }
                if (pinnedMessageCount === this.pinnedMessages.length) {
                    this.pinned_message_count = undefined;
                } else {
                    this.pinnedMessagesState = undefined;
                }
            },
            { initialRun: false }
        );
    }

    /**
     * @param {string} localId
     * @returns {string}
     */
    static localIdToActiveId(localId) {
        if (!localId) {
            return undefined;
        }
        // Transform "Thread,<model> AND <id>" to "<model>_<id>""
        return localId.split(",").slice(1).join("_").replace(" AND ", "_");
    }
    static async getOrFetch(data, fieldNames = []) {
        if (data.model === "discuss.channel") {
            const channel = await this.store["discuss.channel"].getOrFetch(data.id);
            return channel?.thread;
        }
        let thread = this.get(data);
        if (
            data.id > 0 &&
            (!thread || fieldNames.some((fieldName) => thread[fieldName] === undefined))
        ) {
            await this.fetchMissingData(data, fieldNames);
            thread = this.get(data);
            if (!thread?.exists()) {
                return;
            }
        }
        return thread;
    }
    /**
     * Loads the thread data missing from the store. Override to load it from another route.
     *
     * @param {{ model: string, id: number }} data
     * @param {string[]} fieldNames thread fields the caller needs
     */
    static async fetchMissingData(data, fieldNames) {
        // the "mail.thread" store handler only serves internal users
        if (this.store.self_user?.share !== false) {
            return;
        }
        await this.store.fetchStoreData("mail.thread", {
            thread_model: data.model,
            thread_id: data.id,
            request_list: fieldNames,
        });
    }

    autofocus = 0;
    activities = fields.Many("mail.activity");
    sortedActivities = this.computedShallowEqual(() =>
        [...this.activities].sort(
            (a, b) => compareDatetime(a.date_deadline, b.date_deadline) || a.id - b.id
        )
    );
    create_uid = fields.One("res.users");
    /** @type {number} */
    id;
    /** @type {string} */
    uuid;
    /** @type {string} */
    model;
    allMessages = fields.Many("mail.message", {
        inverse: "thread",
    });
    areAttachmentsLoaded = false;
    group_public_id = fields.One("res.groups");
    attachments = fields.Many("ir.attachment");
    sortedAttachments = this.computedShallowEqual(() =>
        [...this.attachments].sort((a1, a2) => a2.id - a1.id)
    );
    can_react = true;
    /** @type {boolean|undefined} */
    close_chat_window;
    composer = fields.One("Composer", {
        compute: () => ({}),
        inverse: "thread",
    });
    counter = 0;
    /** @type {string} */
    defaultSubject;
    /** @type {string} */
    description;
    /** @type {string} */
    display_name;
    followers = fields.Many("mail.followers");
    selfFollower = fields.One("mail.followers");
    /** @type {integer|undefined} */
    followersCount;
    messagesLoader = new ListLoader({
        fetch: ({ routeParams, ...fetchParams }) =>
            this.fetchMessages({ fetchParams, routeParams }),
        getKnownIds: () => this.persistentMessages.map(({ id }) => id),
        Plugins: [LoadAroundPlugin],
    });
    /** Whether messages older than `messages` can be loaded. */
    loadOlder = this.computed(() => this.messagesLoader.state.older === LIST_LOADER_STATUS.IDLE);
    /** Whether messages newer than `messages` can be loaded. */
    loadNewer = this.computed(() => this.messagesLoader.state.newer === LIST_LOADER_STATUS.IDLE);
    get isFocused() {
        return this.isFocusedCounter !== 0;
    }
    isFocusedCounter = 0;
    isLoadingAttachments = false;
    isLoadedPromise = new Promise((resolve) => (this._resolveIsLoaded = resolve));
    isLoaded = false;
    /** @type {Boolean|undefined} */
    has_mail_thread;
    message_main_attachment_id = fields.One("ir.attachment");
    message_needaction_counter = 0;
    message_needaction_counter_bus_id = 0;
    messageInEdition = fields.One("mail.message", { inverse: "threadAsInEdition" });
    /**
     * Contains continuous sequence of messages to show in message list.
     * Messages are ordered from older to most recent.
     * There should not be any hole in this list: there can be unknown
     * messages before start and after end, but there should not be any
     * unknown in-between messages.
     *
     * Content should be fetched and inserted in a controlled way.
     */
    messages = fields.Many("mail.message");
    /**
     * Phantom messages is a snapshot of `messages` while the thread is being loaded.
     * In other words: when thread is not loaded or loading, phantom messages are the
     * messages before thread loading.
     */
    phantomMessages = fields.Many("mail.message");
    /** @type {string} */
    modelName;
    /** @type {string} */
    module_icon;
    /**
     * Contains messages received from the bus that are not yet inserted in
     * `messages` list. This is a temporary storage to ensure nothing is lost
     * when fetching newer messages.
     */
    pendingNewMessages = fields.Many("mail.message");
    /** Posts the pending messages one at a time, in order */
    pendingPostMutex = new Mutex();
    /** @type {'0'|'1'|'2'|'3'} */
    priority;
    /** @type {Array<[string,string]>} */
    priority_definition;
    needactionMessages = fields.Many("mail.message", { inverse: "threadAsNeedaction" });
    sortedNeedactionMessages = this.computedShallowEqual(() =>
        [...this.needactionMessages].sort((m1, m2) => m1.id - m2.id)
    );
    // FIXME: should be in the portal/frontend bundle but live chat can be loaded
    // before portal resulting in the field not being properly initialized.
    portal_partner = fields.One("res.partner");
    status = "new";
    /** @type {Promise<void>|undefined} settled once the last fetch of messages is over */
    fetchMessagesPromise;
    /**
     * Stored scoll position of thread from top in ASC order.
     *
     * @type {number|'bottom'}
     */
    scrollTop = "bottom";
    transientMessages = fields.Many("mail.message");
    /** @type {boolean|undefined} */
    autoTranslateEnabled = this.localStorage(undefined);
    /* The additional recipients are the recipients that are manually added
     * by the user by using the "To" or "Cc" fields of the Chatter. */
    additionalRecipients = fields.Attr([], { asProxy: true });
    recipients = fields.Many("mail.followers");
    /** @type {number|undefined} */
    recipientsCount;
    /** @type {boolean|undefined} */
    is_self_recipient;
    otherRecipientsCount = this.computed(() =>
        this.is_self_recipient ? this.recipientsCount - 1 : this.recipientsCount
    );
    /* The suggested recipients are the recipients that are suggested by the
     * current model and includes the recipients of the last message. (e.g: for
     * a crm lead, the model will suggest the customer associated to the lead). */
    suggestedRecipients = [];
    /** @type {Boolean|undefined} */
    showSubjectInSmallComposer;
    /**
     * similar to suggested recipients, except for the subject and optional per model.
    @type {String|undefined} */
    suggestedSubject;
    /** @type {String[]|undefined} */
    partner_fields;
    /** @type {String|undefined} */
    primary_email_field;
    hasLoadingFailed = false;
    /** @type {Error} */
    loadingFailedError;
    /** @type {boolean|undefined} */
    hasReadAccess;
    /** @type {boolean|undefined} */
    hasWriteAccess;
    canPostOnReadonly;
    /** @type {Boolean} */
    is_editable;
    /** @type {integer|null} */
    highlightMessage = fields.One("mail.message");
    /** @type {String|undefined} */
    access_token;
    /** @type {String|undefined} */
    hash;
    /**
     * Partner id for non channel threads
     *  @type {integer|undefined}
     */
    pid;
    composerDisabled = this.computed(() => this.computeComposerDisabled());
    pinnedMessages = fields.Many("mail.message", { inverse: "threadAsPinned" });
    /** @type {number[]|undefined} */
    pinnedMessageIds;
    /**
     * Server-side value, only kept until the list is loaded. Dynamic value should use
     * "pinnedMessagesCount" instead.
     * @type {number|undefined}
     */
    pinned_message_count;
    /** @type {number|undefined} */
    previousPinnedMessageCount;
    pinnedMessagesCount = this.computed(() =>
        this.pinnedMessagesState === "loaded"
            ? this.pinnedMessages.length
            : this.pinned_message_count ?? this.previousPinnedMessageCount
    );
    /** @type {"loaded"|"loading"|"error"|undefined} */
    pinnedMessagesState;
    sortedPinnedMessages = this.computedShallowEqual(() =>
        [...this.pinnedMessages].sort((m1, m2) => {
            if (m1.pinned_at === m2.pinned_at) {
                return m2.id - m1.id;
            }
            return m1.pinned_at < m2.pinned_at ? 1 : -1;
        })
    );

    async fetchPinnedMessages() {
        if (this.store.self_user?.share !== false) {
            // The "mail.thread" store handler only serves internal users.
            this.pinnedMessagesState = "loaded";
            return;
        }
        if (this.pinnedMessagesState === "loading") {
            return;
        }
        this.previousPinnedMessageCount = this.pinnedMessagesCount;
        this.pinnedMessagesState = "loading";
        const previouslyPinnedAt = new Map(this.pinnedMessages.map((m) => [m, m.pinned_at]));
        this.pinnedMessageIds = undefined;
        // Reset to detect a count received while the list loads, even when it is the same.
        this.pinned_message_count = undefined;
        try {
            await this.store.fetchStoreData("mail.thread", {
                thread_model: this.model,
                thread_id: this.id,
                request_list: ["pinnedMessages"],
            });
        } catch (e) {
            this.pinned_message_count ??= this.previousPinnedMessageCount;
            this.pinnedMessagesState = "error";
            throw e;
        }
        if (this.pinnedMessageIds) {
            // Messages (un)pinned while the list loads keep their newer pinned_at.
            const pinnedIds = new Set(this.pinnedMessageIds);
            for (const [message, pinnedAt] of previouslyPinnedAt) {
                if (!pinnedIds.has(message.id) && message.pinned_at === pinnedAt) {
                    message.pinned_at = undefined;
                }
            }
        }
        if (this.pinned_message_count === this.pinnedMessages.length) {
            this.pinned_message_count = undefined;
        }
        this.pinnedMessagesState = this.pinned_message_count === undefined ? "loaded" : undefined;
    }

    get accessRestrictedToGroupText() {
        if (this.channel?.channel_type === "chat") {
            return false;
        }
        if (!this.group_public_id?.full_name) {
            return _t("Accessible to anyone with the link");
        }
        return _t('Access restricted to group "%(groupFullName)s"', {
            groupFullName: this.group_public_id.full_name,
        });
    }

    get busChannel() {
        return `${this.model}_${this.id}`;
    }

    attachmentsInWebClientView = this.computedShallowEqual(() => {
        const attachments = this.attachments.filter(
            (attachment) => (attachment.isPdf || attachment.isImage) && !attachment.uploading
        );
        attachments.sort((a1, a2) => a2.id - a1.id);
        return attachments;
    });

    get canPostMessage() {
        return this.hasWriteAccess || (this.hasReadAccess && this.canPostOnReadonly);
    }

    get isUnread() {
        return this.needactionMessages.length > 0;
    }

    /**
     * Return the name of the given persona to display in the context of this
     * thread.
     *
     * @param {import("models").Persona} persona
     * @returns {string}
     */
    getPersonaName(persona) {
        return persona?.displayName || persona?.name;
    }

    get displayName() {
        return this.channel?.displayName ?? this.display_name;
    }

    get avatarUrl() {
        return this.channel?.avatarUrl ?? this.module_icon ?? this.store.DEFAULT_AVATAR;
    }

    get isTransient() {
        return !this.id || this.id < 0;
    }

    get lastEditableMessageOfSelf() {
        const editableMessagesBySelf = this.nonEmptyMessages.filter(
            (message) => message.isSelfAuthored && message.editable
        );
        if (editableMessagesBySelf.length > 0) {
            return editableMessagesBySelf.at(-1);
        }
        return null;
    }

    get needactionCounter() {
        return this.message_needaction_counter;
    }

    newestMessage = fields.One("mail.message", {
        inverse: "threadAsNewest",
        compute() {
            return this.messages.at(-1);
        },
    });

    get newestPersistentMessage() {
        return this.messages.findLast((msg) => msg.persistent);
    }

    newestPersistentAllMessages = this.computedShallowEqual(() => {
        const allPersistentMessages = this.allMessages.filter((message) => message.persistent);
        allPersistentMessages.sort((m1, m2) => m2.id - m1.id);
        return allPersistentMessages;
    });

    newestPersistentOfAllMessage = this.computed(() => this.newestPersistentAllMessages[0]);

    get newestPersistentCommentOfAllMessages() {
        return this.newestPersistentAllMessages.find((e) => e.message_type === "comment");
    }

    get oldestPersistentMessage() {
        return this.messages.find((msg) => msg.persistent);
    }

    computeComposerDisabled() {}

    get isEmpty() {
        return this.messages.length === 0;
    }

    nonEmptyMessages = this.computedShallowEqual(() =>
        this.messages.filter((message) => !message.isEmpty)
    );
    persistentMessages = this.computedShallowEqual(() =>
        this.messages.filter((message) => message.persistent)
    );

    get prefix() {
        return this.channel?.isChatChannel ? "@" : "#";
    }

    get rpcParams() {
        return {};
    }

    async checkReadAccess() {
        await this.store["mail.thread"].getOrFetch(this, ["hasReadAccess"]);
        return this.hasReadAccess;
    }

    /**
     * @param {Object} [options]
     * @param {MessageFetchParams} [options.fetchParams]
     * @param {MessageRouteParams} [options.routeParams]
     */
    async fetchMessages({ fetchParams = {}, routeParams = {} } = {}) {
        this.status = "loading";
        if (!this.channel && !this.id) {
            this.isLoaded = true;
            return [];
        }
        const { promise, resolve } = Promise.withResolvers();
        this.fetchMessagesPromise = promise;
        try {
            const { messages } = await this.fetchMessagesData({ fetchParams, routeParams });
            this.loadingFailedError = undefined;
            this.hasLoadingFailed = false;
            return messages.reverse();
        } catch (e) {
            this.hasLoadingFailed = true;
            this.loadingFailedError = e;
            throw e;
        } finally {
            this.isLoaded = true;
            this.status = "ready";
            resolve();
        }
    }

    /**
     * @param {Object} [options]
     * @param {MessageFetchParams} [options.fetchParams]
     * @param {MessageRouteParams} [options.routeParams]
     * @returns {Promise<{messages: number[]}>}
     */
    async fetchMessagesData({
        fetchParams: { after, around, before, exclude_ids, limit } = {},
        routeParams = {},
    } = {}) {
        // ordered messages received: newest to oldest
        return await this.store.fetchStoreData(
            this.getFetchRoute(),
            {
                ...this.getFetchParams(),
                ...routeParams,
                fetch_params: {
                    limit: limit ?? this.initialFetchLimit,
                    after,
                    around,
                    before,
                    exclude_ids,
                },
            },
            { readonly: false, requestData: true }
        );
    }

    /**
     * @param {Object} [options]
     * @param {import("@mail/utils/common/list_loader").ListLoaderEpoch} [options.epoch="older"]
     */
    async fetchMoreMessages({ epoch = LIST_LOADER_EPOCH.OLDER } = {}) {
        if (
            this.status === "loading" ||
            (epoch === LIST_LOADER_EPOCH.OLDER && !this.loadOlder) ||
            (epoch === LIST_LOADER_EPOCH.NEWER && !this.loadNewer)
        ) {
            return;
        }
        let messages;
        try {
            messages = await this.messagesLoader.load(epoch, { limit: this.moreFetchLimit });
        } catch {
            return;
        }
        if (!messages) {
            // There might have been a jump to message during RPC fetch: the fetched messages
            // are not contiguous to the current ones.
            return;
        }
        this._insertFetchedMessages(messages);
        if (epoch === LIST_LOADER_EPOCH.NEWER && !this.loadNewer) {
            this._insertFetchedMessages(this.pendingNewMessages);
            this._enrichMessagesWithPending();
        }
        this._enrichMessagesWithTransient();
        this.pendingNewMessages = [];
    }

    /**
     * Put back the pending messages after the newest ones have been loaded.
     *
     * They are not on the server, so loading messages drops them.
     */
    _enrichMessagesWithPending() {
        const pendingMessages = this.allMessages.filter(
            (message) => message.isPending && message.notIn(this.messages)
        );
        pendingMessages.sort((m1, m2) => m1.id - m2.id);
        this.messages.push(...pendingMessages);
    }

    selvesBySequence = this.computedShallowEqual(() =>
        this.computeSelvesBySequence().sort((a, b) => a.sequence - b.sequence)
    );

    computeSelvesBySequence() {
        return [...this.store.selvesBySequence];
    }

    /**
     * Get the effective persona performing actions on this thread.
     * Priority order: logged-in user, portal partner (token-authenticated), guest.
     *
     * @returns {import("models").ResPartner | import("models").MailGuest}
     */
    get effectiveSelf() {
        return this.selvesBySequence[0]?.self;
    }

    /**
     * Load the messages that are newer than the loaded ones, or the newest messages if the
     * thread is not loaded yet.
     *
     * @param {Object} [options]
     * @param {MessageRouteParams} [options.routeParams]
     */
    async fetchNewMessages({ routeParams = {} } = {}) {
        if (
            this.status === "loading" ||
            (this.isLoaded && !this.hasLoadingFailed && this.channel)
        ) {
            return;
        }
        const isIncremental = this.canFetchNewMessagesIncrementally;
        if (!isIncremental && this.isLoaded) {
            this.messages.splice(0, this.messages.length);
        }
        const options = { limit: this.initialFetchLimit, params: { routeParams } };
        let messages;
        try {
            // Loaded from the newest fetched message, excluding the ones added since: messages
            // missed in between (e.g. posted by others before an own post) are loaded too.
            messages = isIncremental
                ? await this.messagesLoader.load(LIST_LOADER_EPOCH.NEWER, {
                      force: true,
                      ...options,
                  })
                : await this.messagesLoader.shared.around.loadAround(undefined, options);
        } catch {
            return;
        }
        if (messages) {
            this._insertFetchedMessages(messages);
        }
    }

    /**
     * Fetches the messages to show when the thread is opened.
     *
     * @param {Object} [options]
     * @param {MessageRouteParams} [options.routeParams]
     */
    async fetchInitialMessages({ routeParams = {} } = {}) {
        return this.fetchNewMessages({ routeParams });
    }

    /**
     * Whether `fetchNewMessages` loads the messages newer than the loaded ones, rather than
     * reloading the newest messages from scratch.
     */
    get canFetchNewMessagesIncrementally() {
        return this.isLoaded && Boolean(this.newestPersistentMessage);
    }

    get initialFetchLimit() {
        return this.store.FETCH_LIMIT;
    }

    get moreFetchLimit() {
        return this.store.FETCH_LIMIT;
    }

    getFetchParams() {
        if (this.channel) {
            return { channel_id: this.id };
        }
        return {
            thread_id: this.id,
            thread_model: this.model,
            ...(Object.keys(this.rpcParams).length > 0 && { access_params: this.rpcParams }),
        };
    }

    getFetchRoute() {
        if (this.channel) {
            return "/discuss/channel/messages";
        }
        return this.fetchRouteChatter;
    }

    get fetchRouteChatter() {
        return "/mail/thread/messages";
    }

    /** @param {number} [messageId] */
    isLoadedAround(messageId) {
        return this.messages.some(({ id }) => id === messageId);
    }

    /**
     * Get ready to jump to a message in a thread. This method will fetch the
     * messages around the message to jump to if required, and update the thread
     * messages accordingly.
     *
     * @param {Object} options
     * @param {number} [options.messageId]
     * @param {MessageRouteParams} [options.routeParams]
     */
    async loadAround({ messageId, routeParams = {} } = {}) {
        if (this.status === "loading") {
            // Jumps wait for the running load, e.g. the fetch of new messages after a post.
            await this.fetchMessagesPromise;
        }
        if (this.status === "loading" || (this.isLoaded && this.isLoadedAround(messageId))) {
            return;
        }
        this.isLoaded = false;
        this.scrollTop = undefined;
        const anchor = !messageId && messageId !== 0 ? undefined : messageId;
        const limit = anchor === undefined ? this.moreFetchLimit : this.moreFetchLimit * 2;
        const knownMessages = [...this.messages];
        let messages;
        try {
            this.phantomMessages = this.messages;
            messages = await this.messagesLoader.shared.around.loadAround(anchor, {
                limit,
                params: { routeParams },
            });
        } catch {
            this.isLoaded = true;
            return;
        }
        this.isLoaded = true;
        if (!messages) {
            return;
        }
        const receivedMessages = this.messages.filter((message) => message.notIn(knownMessages));
        this.messages = messages;
        this.phantomMessages = [];
        this._enrichMessagesWithTransient();
        if (!this.loadNewer) {
            const missingMessages = receivedMessages.filter(
                (message) => !message.isPending && message.notIn(this.messages)
            );
            this.messages.push(...missingMessages);
            this._enrichMessagesWithPending();
        }
    }

    /**
     * Keep only the two newest pages of a channel at the bottom: one may not fill a tall view.
     * Older pending messages are kept, as they are not on the server. Transient ones are dropped.
     */
    unloadOlderMessages() {
        const count = this.messages.length - 2 * this.initialFetchLimit;
        if (
            !this.channel ||
            count <= 0 ||
            this.status === "loading" ||
            this.scrollTop !== "bottom" ||
            this.loadNewer ||
            !this.isLoaded
        ) {
            return;
        }
        const oldestId = this.messages.slice(count).find((message) => message.persistent)?.id;
        if (oldestId === undefined) {
            return;
        }
        const olderMessages = this.messages.slice(0, count);
        this.messages.splice(0, count, ...olderMessages.filter((m) => m.isPending));
        this.transientMessages.delete(...olderMessages.filter((m) => m.is_transient));
        this.messagesLoader.shared.around.unloadOlder(oldestId);
    }

    /**
     * Insert the given messages at their place in `messages`, ordered by id.
     *
     * @param {import("models").Message[]} messages
     */
    _insertFetchedMessages(messages) {
        const knownIds = new Set(this.messages.map(({ id }) => id));
        const messagesToAdd = messages.filter(({ id }) => !knownIds.has(id));
        const newestId = this.messages.at(-1)?.id ?? -Infinity;
        this.messages.push(...messagesToAdd);
        // Messages are not necessarily given in order, e.g. pending messages from the bus.
        if (messagesToAdd.some(({ id }, i) => id < (i ? messagesToAdd[i - 1].id : newestId))) {
            this.messages.sort((m1, m2) => m1.id - m2.id);
        }
    }

    async markAllMessagesAsRead() {
        await this.store.orm.silent.call("mail.message", "mark_all_as_read", [
            [
                ["model", "=", this.model],
                ["res_id", "=", this.id],
            ],
        ]);
        this.message_needaction_counter = 0;
    }

    /**
     * @param {Object} [options] used in overrides
     */
    markAsRead(options) {
        const newestPersistentMessage = this.newestPersistentOfAllMessage;
        if (!newestPersistentMessage && !this.isLoaded) {
            this.isLoadedPromise
                .then(() => new Promise(setTimeout))
                .then(() => this.markAsRead(options));
            return;
        }
        if (this.message_needaction_counter > 0) {
            this.markAllMessagesAsRead();
        }
    }

    messagePin(message) {
        this.setMessagePin(message, true).then(() => {
            const closeFn = this.store.notification.add(_t("Message pinned"), {
                buttons: [
                    {
                        name: _t("Undo"),
                        onClick: () => {
                            this.messageUnpin(message);
                            closeFn();
                        },
                    },
                ],
                type: "success",
            });
        });
    }

    messageUnpin(message) {
        this.setMessagePin(message, false).then(() => {
            const closeFn = this.store.notification.add(_t("Message unpinned"), {
                buttons: [
                    {
                        name: _t("Undo"),
                        onClick: () => {
                            this.messagePin(message);
                            closeFn();
                        },
                    },
                ],
                type: "success",
            });
        });
    }

    /** @param {import("models").Message} message */
    onNewSelfMessage(message) {
        this.channel?.onNewSelfMessage(message);
    }

    /**
     * @param {import("models").ThreadOpenOptions} [options]
     * @return {boolean} true if the thread was opened, false otherwise
     */
    open(options) {
        return false;
    }

    async openChatWindow({
        focus = false,
        fromMessagingMenu,
        bypassCompact,
        swapOpened,
        highlight,
    } = {}) {
        const thread = await this.store["mail.thread"].getOrFetch(this);
        if (!thread) {
            return;
        }
        await this.store.chatHub.initPromise;
        this.channel.chatWindow = { fromMessagingMenu, bypassCompact };
        this.channel.chatWindow.open({ focus, swapOpened, highlight });
        return this.channel.chatWindow;
    }

    async closeChatWindow() {
        await this.store.chatHub.initPromise;
        this.channel?.chatWindow?.close();
    }

    /**
     * @param {import("models").Message} message
     * @param {import("models").Message} [tmpMsg]
     */
    addOrReplaceMessage(message, tmpMsg) {
        // Only self messages replace tmpMsg, once its post is sent, failed or not: other tabs can
        // reuse its id
        if (
            tmpMsg &&
            tmpMsg.in(this.messages) &&
            message.isSelfAuthored &&
            !tmpMsg.isWaitingToPost
        ) {
            this.messages.splice(this.messages.indexOf(tmpMsg), 1, message);
            // posted, even if the response to its post failed
            tmpMsg.isPending = false;
            tmpMsg.resolvePost?.(message);
            return;
        }
        if (this.loadNewer && this.isLoaded) {
            // ignored: it will be fetched with the newer messages
            return;
        }
        this.messages.add(message);
        this.unloadOlderMessages();
    }

    /**
     *  @param {ReturnType<import("@odoo/owl").markup>} body
     *  @param {Object} postData
     *  @param {Promise<import("models").Attachment>[]} [postData.attachmentUploadPromises]
     *      uploads of the attachments of a channel message, from `detachUploads`
     *  @param {Object} extraData
     *  @returns {Promise<import("models").Message|undefined>} the posted message, undefined
     *      when discarded. A failed channel message resolves it once retried or deleted.
     */
    async post(body, postData = {}, extraData = {}) {
        let tmpMsg;
        postData.attachments = postData.attachments ? [...postData.attachments] : []; // to not lose them on composer clear
        const { attachments, parentId, attachmentUploadPromises } = postData;
        const params = await this.store.getMessagePostParams({ body, postData, thread: this });
        Object.assign(params, extraData);
        const tmpId = this.store.getNextTemporaryId();
        params.context = { ...user.context, ...params.context, temporary_id: tmpId };
        if (parentId) {
            params.post_data.parent_id = parentId;
        }
        if (!this.channel) {
            params.thread_id = this.id;
            params.thread_model = this.model;
        } else {
            const tmpData = {
                id: tmpId,
                message_type: params.post_data.message_type,
                attachment_ids: attachments,
            };
            if (this.store.self_user) {
                tmpData.author_id = this.store.self_user.partner_id;
            } else {
                tmpData.author_guest_id = this.store.self_guest;
            }
            if (parentId) {
                tmpData.parent_id = this.store["mail.message"].get(parentId);
            }
            const { promise: postPromise, resolve: resolvePost } = Promise.withResolvers();
            tmpMsg = this.store["mail.message"].insert({
                ...tmpData,
                body: await generateEmojisOnHtml(body),
                isPending: true,
                postParams: params,
                resolvePost,
                thread: this,
            });
            this.messages.push(tmpMsg);
            this.unloadOlderMessages();
            if (attachmentUploadPromises) {
                // The post, which marks as read too, can come much later.
                this.markAsRead();
            }
            this.onNewSelfMessage(tmpMsg);
            await this._postPendingMessage(
                tmpMsg,
                attachmentUploadPromises &&
                    this._receiveUploads(tmpMsg, attachments, attachmentUploadPromises)
            );
            return postPromise;
        }
        const data = await this.store.doMessagePost(params);
        if (!data) {
            return;
        }
        return this._insertPostedMessage(data);
    }

    /**
     * Post a pending message when its turn comes.
     *
     * It waits for the previous messages, then for its own uploads. A failed
     * upload holds it, and the next messages with it.
     *
     * @param {import("models").Message} tmpMsg
     * @param {Promise} [uploadsPromise] see `_receiveUploads`
     * @returns {Promise<import("models").Message|undefined>} the posted message, undefined
     *  when it failed or was discarded
     */
    async _postPendingMessage(tmpMsg, uploadsPromise) {
        tmpMsg.isWaitingToPost = true;
        const data = await this.pendingPostMutex.exec(async () => {
            await uploadsPromise;
            while (
                tmpMsg.exists() &&
                tmpMsg.attachment_ids.some(({ uploadError }) => uploadError)
            ) {
                // Not posted without its files, nor the next messages before it.
                const { promise: resumePromise, resolve: resumePost } = Promise.withResolvers();
                tmpMsg.resumePost = resumePost;
                this.updateUploadFailure(tmpMsg);
                await resumePromise;
            }
            await this._beforePendingMessagePost(tmpMsg);
            if (!tmpMsg.exists()) {
                return;
            }
            tmpMsg.resumePost = undefined;
            tmpMsg.isWaitingToPost = false;
            // Messages received meanwhile are before it on the server: show
            // them before it, and before the messages queued behind it.
            const index = this.messages.indexOf(tmpMsg);
            const nextMessages = index === -1 ? [] : this.messages.slice(index);
            if (nextMessages.some(({ isPending }) => !isPending)) {
                this.messages.splice(
                    index,
                    nextMessages.length,
                    ...nextMessages.filter(({ isPending }) => !isPending),
                    ...nextMessages.filter(({ isPending }) => isPending)
                );
            }
            // undefined is not sent
            tmpMsg.postParams.context.mail_keep_unread =
                this.channel?.hasUnreadSince(tmpMsg) || undefined;
            return this._doPendingMessagePost(tmpMsg);
        });
        if (!data) {
            return;
        }
        return this._insertPostedMessage(data, tmpMsg);
    }

    /**
     * Hook called once a pending message is the next one to post, which waits for its result.
     *
     * @param {import("models").Message} _tmpMsg might be discarded already
     */
    async _beforePendingMessagePost(_tmpMsg) {}

    /**
     * Replace the temporary attachments of a pending message as their uploads end.
     *
     * The message is discarded once all its uploads are cancelled.
     *
     * @param {import("models").Message} tmpMsg
     * @param {import("models").Attachment[]} attachments
     * @param {Promise<import("models").Attachment|undefined>[]} attachmentUploadPromises uploads
     *  of these attachments, from `detachUploads`
     * @returns {Promise} resolved once all uploads ended
     */
    _receiveUploads(tmpMsg, attachments, attachmentUploadPromises) {
        return Promise.all(
            attachments.map(async (attachment, index) => {
                const uploaded = await attachmentUploadPromises[index];
                if (!uploaded) {
                    // a failed upload keeps its attachment, unlike a cancelled one
                    if (tmpMsg.exists() && !tmpMsg.attachment_ids.length) {
                        tmpMsg.delete();
                    }
                    return;
                }
                if (uploaded.eq(attachment)) {
                    return;
                }
                const attachmentIndex = tmpMsg.exists()
                    ? tmpMsg.attachment_ids.indexOf(attachment)
                    : -1;
                if (attachmentIndex !== -1) {
                    tmpMsg.attachment_ids.splice(attachmentIndex, 1, uploaded);
                }
                attachment.delete();
            })
        );
    }

    /**
     * @param {import("models").Message} tmpMsg
     * @returns {Promise<Object|undefined>} the result of the post, undefined when it failed
     */
    _doPendingMessagePost(tmpMsg) {
        const params = tmpMsg.postParams;
        const attachments = tmpMsg.attachment_ids;
        if (attachments.length) {
            Object.assign(params.post_data, {
                attachment_ids: attachments.map(({ id }) => id),
                attachment_tokens: attachments.map(({ ownership_token }) => ownership_token),
            });
        } else {
            delete params.post_data.attachment_ids;
            delete params.post_data.attachment_tokens;
        }
        return this.store.doMessagePost(params, tmpMsg);
    }

    /**
     * Retry a message that failed to be posted.
     *
     * Its failed files are uploaded again first. If one is too large, the
     * message keeps waiting until that file is removed.
     *
     * @param {import("models").Message} tmpMsg
     */
    async repostMessage(tmpMsg) {
        if (
            tmpMsg.attachment_ids.some(({ uploadError }) => uploadError === UPLOAD_ERROR.TOO_LARGE)
        ) {
            this.updateUploadFailure(tmpMsg);
            return;
        }
        tmpMsg.postFailRedo = undefined;
        tmpMsg.postFailMessage = undefined;
        if (!tmpMsg.resumePost) {
            this.messages.delete(tmpMsg);
            this.messages.add(tmpMsg);
            await this._postPendingMessage(tmpMsg);
            return;
        }
        const failedAttachments = tmpMsg.attachment_ids.filter(({ uploadError }) => uploadError);
        let uploadsPromise;
        if (failedAttachments.length) {
            const uploadService = this.store.env.services["mail.attachment_upload"];
            uploadsPromise = this._receiveUploads(
                tmpMsg,
                failedAttachments,
                uploadService.retryUploads(failedAttachments, this)
            );
        }
        tmpMsg.resumePost(uploadsPromise);
    }

    /**
     * Update the failure shown on a message held by its uploads.
     *
     * Clicking it retries the uploads, or edits the message when a file is too
     * large. Without failed files left, the message is posted, or discarded if
     * it has no file at all.
     *
     * @param {import("models").Message} tmpMsg
     */
    updateUploadFailure(tmpMsg) {
        if (!tmpMsg.attachment_ids.length) {
            tmpMsg.delete();
            return;
        }
        const names = (error) =>
            formatList(
                tmpMsg.attachment_ids
                    .filter(({ uploadError }) => uploadError === error)
                    .map(({ name }) => name)
            );
        const tooLargeNames = names(UPLOAD_ERROR.TOO_LARGE);
        const failedNames = names(UPLOAD_ERROR.FAILED);
        if (tooLargeNames) {
            tmpMsg.postFailMessage = _t(
                "Too large to be uploaded: %(file_names)s. Click to edit the message",
                { file_names: tooLargeNames }
            );
            tmpMsg.postFailRedo = () => tmpMsg.enterEditMode();
        } else if (failedNames) {
            tmpMsg.postFailMessage = _t("Failed to upload %(file_names)s. Click to retry", {
                file_names: failedNames,
            });
            tmpMsg.postFailRedo = () => this.repostMessage(tmpMsg);
        } else {
            this.repostMessage(tmpMsg);
        }
    }

    /** Discard the messages of this thread that are not sent yet, with their uploads. */
    discardUnpostedMessages() {
        const messages = this.store.unpostedMessages.filter(({ thread }) => thread?.eq(this));
        for (const message of messages) {
            message.remove();
        }
    }

    /**
     * Show the posted message in this thread, in place of its pending message.
     *
     * @param {Object} data the result of the post
     * @param {import("models").Message} [tmpMsg]
     * @returns {import("models").Message}
     */
    _insertPostedMessage(data, tmpMsg) {
        this.store.insert(data.store_data);
        /** @type {import("models").Message} */
        const message = this.store["mail.message"].get(data.message_id);
        this.addOrReplaceMessage(message, tmpMsg);
        if (!tmpMsg?.postParams.context.mail_keep_unread) {
            this.onNewSelfMessage(message);
        }
        tmpMsg?.resolvePost?.(message);
        // Only delete the temporary message now that seen_message_id is updated
        // to avoid flickering.
        tmpMsg?.delete();
        if (message.hasLink && this.store.hasLinkPreviewFeature) {
            rpc("/mail/link_preview", { message_id: message.id }, { silent: true });
        }
        return message;
    }

    /** @param {number} index */
    async setMainAttachmentFromIndex(index) {
        this.message_main_attachment_id = this.attachmentsInWebClientView[index];
        await this.store.orm.call("ir.attachment", "register_as_main_attachment", [
            this.message_main_attachment_id.id,
        ]);
    }

    async setMessagePin(message, pinned) {
        await this.store.orm.call(this.model, "set_message_pin", [this.id], {
            message_id: message.id,
            pinned,
        });
    }

    get shouldMarkAsReadOnFocus() {
        return this.scrollTop === "bottom" && !this.scrollUnread && !this.channel?.markedAsUnread;
    }

    get shouldTranslateNewMessages() {
        return this.autoTranslateEnabled;
    }

    /** Code of the language to translate the messages into, the one of the user when undefined. */
    translationTargetLang() {}

    /**
     * Following a load more or load around, listing of messages contains persistent messages.
     * Transient messages are missing, so this function puts known transient messages at the
     * right place in message list of thread.
     */
    _enrichMessagesWithTransient() {
        for (const message of this.transientMessages) {
            if (message.id < this.oldestPersistentMessage && !this.loadOlder) {
                this.messages.unshift(message);
            } else if (message.id > this.newestPersistentMessage && !this.loadNewer) {
                this.messages.push(message);
            } else {
                let afterIndex = this.messages.findIndex((msg) => msg.id > message.id);
                if (afterIndex === -1) {
                    afterIndex = this.messages.length + 1;
                }
                this.messages.splice(afterIndex - 1, 0, message);
            }
        }
    }
}

Thread.register();
