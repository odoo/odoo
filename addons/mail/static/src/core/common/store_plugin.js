import { BusPlugin } from "@bus/services/bus_plugin";
import { MultiTabPlugin } from "@bus/multi_tab_plugin";
import { PresencePlugin } from "@bus/services/presence_plugin";
import { ImStatusPlugin } from "@mail/core/common/im_status_plugin";
import { partnerCompareRegistry } from "@mail/core/common/partner_compare";
import { renderPartnerMention } from "@mail/core/common/partner_mention";
import { SoundEffectsPlugin } from "@mail/core/common/sound_effects_plugin";
import { Store as BaseStore, fields, makeStore } from "@mail/model/export";
import { formatLocalDateTime, resolveTimeZoneName } from "@mail/utils/common/dates";
import {
    attClassObjectToString,
    generateEmojisOnHtml,
    getPartnerMentionName,
    PARTNER_MENTION_SELECTOR,
} from "@mail/utils/common/format";

import { Plugin, proxy, usePlugin } from "@odoo/owl";

import { location } from "@web/core/browser/browser";
import { cookie } from "@web/core/browser/cookie";
import { isMobileOS } from "@web/core/browser/feature_detection";
import { DebugModePlugin } from "@web/core/debug_mode_plugin";
import { DialogPlugin } from "@web/core/dialog/dialog_plugin";
import { _t } from "@web/core/l10n/translation";
import { normalize } from "@web/core/l10n/utils";
import { rpc, RPCError } from "@web/core/network/rpc";
import { NotificationPlugin } from "@web/core/notifications/notification_plugin";
import { ORM } from "@web/core/orm_plugin";
import { PopoverPlugin } from "@web/core/popover/popover_plugin";
import { registry } from "@web/core/registry";
import { services } from "@web/core/services";
import { UIPlugin } from "@web/core/ui/ui_plugin";
import { user } from "@web/core/user";
import { Mutex } from "@web/core/utils/concurrency";
import { renderToElement } from "@web/core/utils/render";
import { debounce } from "@web/core/utils/timing";
import { getOrigin, imageUrl } from "@web/core/utils/urls";
import { session } from "@web/session";
import { isMarkup, createDocumentFragmentFromContent } from "@web/core/utils/html";
import { useEnv } from "@web/owl2/utils";

const { DateTime } = luxon;

/**
 * @typedef {{isSpecial: boolean, channel_types: string[], label: string, displayName: string, description: string}} SpecialMention
 */

let prevLastMessageId = null;
let temporaryIdOffset = 0.01;

export class Store extends BaseStore {
    static FETCH_DATA_DEBOUNCE_DELAY = 1;
    static OTHER_LONG_TYPING = 60000;

    FETCH_LIMIT = 30;
    DEFAULT_AVATAR = "/mail/static/src/img/smiley/avatar.jpg";

    isReadyPromise = new Promise((resolve) => (this._resolveIsReady = resolve));
    self_guest = fields.One("mail.guest");
    self_user = fields.One("res.users");
    /** This is the current logged partner / guest */
    get self() {
        return this.self_user?.partner_id || this.self_guest;
    }
    /** @type {{self: import("models").ResPartner | import("models").MailGuest, sequence: number}[]} */
    selvesBySequence = this.computedShallowEqual(
        () => {
            const result = [];
            if (this.self_user?.partner_id) {
                result.push({ self: this.self_user.partner_id, sequence: 10 });
            }
            if (this.self_guest) {
                result.push({ self: this.self_guest, sequence: 30 });
            }
            return result.sort((a, b) => a.sequence - b.sequence);
        },
        { nested: true }
    );
    /** @type {boolean} */
    hasCannedResponses;
    hasGifPickerFeature = false;
    initialized = false;
    /**
     * Indicates whether the current user is using the application through the
     * public page.
     */
    inPublicPage = false;
    /**
     * Color scheme of the public page.
     *
     * @type {"light"|"dark"|undefined}
     */
    publicColorScheme;
    /** @type {boolean|undefined} */
    isOdooWhiteTheme;
    odoobot = fields.One("res.partner");
    useMobileView = this.computed(() => this.store.ui.isSmall() || isMobileOS());
    /** @type {number|undefined} id of the mail.action_discuss action */
    action_discuss_id;
    /** @type {number|undefined} */
    emailActivityTypeId;
    /** @type {number} */
    internalUserGroupId;
    mt_comment = fields.One("mail.message.subtype");
    mt_important_notification = fields.One("mail.message.subtype");
    mt_note = fields.One("mail.message.subtype");
    /** @type {boolean} */
    hasMessageTranslationFeature;
    /** @type {string|undefined} language messages are translated into by default, such as "fr" or "zh-CN" */
    translationDefaultLang;
    /** @type {[code: string, name: string][]} languages Google translates into */
    translationLanguages = [];
    hasLinkPreviewFeature = true;
    chatHub = this.computed(() => this.ChatHub.insert({}));
    failures = fields.Many("Failure");
    /** Messages not posted yet, lost when leaving the page */
    unpostedMessages = fields.Many("mail.message", { inverse: "storeAsUnposted" });
    sortedFailures = this.computedShallowEqual(() =>
        [...this.failures].sort((f1, f2) => {
            if (f1.lastMessage?.id && !f2.lastMessage?.id) {
                return -1;
            }
            if (!f1.lastMessage?.id && f2.lastMessage?.id) {
                return 1;
            }
            return f2.lastMessage?.id - f1.lastMessage?.id || f2.id - f1.id;
        })
    );
    /** local settings of the current device (not stored server side) */
    settings = this.computed(() => this.Settings.insert({}));

    /**
     * @param {import("luxon").DateTime<true>} [datetime]
     * @returns {number} days from the start of today, 1 being tomorrow
     */
    daysUntil(datetime) {
        if (!datetime) {
            return 0;
        }
        return datetime.diff(this.startOfToday, "days").days;
    }

    /**
     * @param {string} [tz]
     */
    localTimeIn(tz) {
        const partnerTz = resolveTimeZoneName(tz);
        const selfTz = resolveTimeZoneName(this.self?.tz);
        if (
            !partnerTz ||
            !selfTz ||
            [partnerTz, selfTz].includes("local") ||
            partnerTz === selfTz
        ) {
            return null;
        }
        return formatLocalDateTime(partnerTz, selfTz, this.startOfMinute);
    }

    /**
     * Start of the current minute, made again when the minute changes:
     * nothing observes the clock, so what shows a time reads this.
     */
    startOfMinute = this.computedUntilStale(
        () => DateTime.now().startOf("minute"),
        (startOfMinute) => startOfMinute.plus({ minutes: 1 }).diffNow().toMillis()
    );

    /**
     * Start of the current day, made again when the day changes: nothing
     * observes the clock, so what derives from today reads this.
     */
    startOfToday = this.computedUntilStale(
        () => DateTime.now().startOf("day"),
        (startOfToday) => startOfToday.plus({ days: 1 }).diffNow().toMillis()
    );

    /** @type {[[string, any, import("models").DataResponse]]} */
    fetchParams = fields.Attr([], { asProxy: true });
    fetchSilent = true;

    cannedReponses = this.makeCachedFetchData("mail.canned.response");

    specialMentions = [
        {
            isSpecial: true,
            label: "everyone",
            channel_types: ["channel", "group"],
            displayName: "Everyone",
            description: _t("Notify all members of this conversation"),
        },
        {
            isSpecial: true,
            label: "here",
            channel_types: ["channel", "group"],
            displayName: "Here",
            description: _t("Notify all members of this conversation who are online"),
        },
    ];

    isNotificationPermissionDismissed = this.localStorage(false);

    messagePostMutex = new Mutex();

    /** @type {DebugModePlugin} */
    debugMode;
    /** @type {PopoverPlugin} */
    popover;
    /** @type {UIPlugin} */
    ui;
    /** @type {DialogPlugin} */
    dialog;
    /** @type {BusPlugin} */
    bus;
    /** @type {MultiTabPlugin} */
    multiTab;
    /** @type {import("@web/webclient/actions/action_plugin").ActionPlugin | undefined} */
    action;
    /** @type {NotificationPlugin} */
    notification;
    /** @type {ORM} */
    orm;
    /** @type {SoundEffectsPlugin} */
    soundEffects;
    /** @type {ImStatusPlugin} */
    imStatus;
    /** @type {PresencePlugin} */
    presence;

    /** @param {Readonly<Record<string, any>>} [ancestors] @see useAncestors */
    discussDropdownMenuClass(ancestors) {
        return attClassObjectToString({
            "o-discuss-dropdownMenu d-flex flex-column": true,
            "o-discussCallTheme": Boolean(ancestors?.inDiscussCallTheme),
        });
    }

    /**
     * @param {Object} params post message data
     * @param {import("models").Message} tmpMessage the associated temporary message
     */
    async doMessagePost(params, tmpMessage) {
        return this.messagePostMutex.exec(async () => {
            let res;
            try {
                res = await rpc("/mail/message/post", params, { silent: true });
            } catch (err) {
                if (!tmpMessage) {
                    throw err;
                }

                tmpMessage.postFailMessage = err.data?.message
                    ? _t("Failed to post the message (%s). Click to retry", err.data?.message)
                    : _t("Failed to post the message. Click to retry");
                tmpMessage.postFailRedo = () => tmpMessage.thread.repostMessage(tmpMessage);
            }
            return res;
        });
    }

    /**
     * Ensure `initialize` is executed exactly once. Exposed as a separate function to
     * allow overriding store initialization.
     */
    ensureInitialized() {
        if (this.initialized) {
            return;
        }
        this.initialized = true;
        this.initialize();
    }

    /**
     * @param {string} name
     * @param {any} params
     * @param {Object} [options={}]
     * @param {boolean} [options.requestData=false] when set to true, the return promise will
     *  resolve only when the requested data are returned (the data might come later, from another
     *  RPC or a bus notification for example). When set to false (the default), the return promise
     *  will resolve as soon as the RPC is done. This is intended to be true only for requests that
     *  will be resolved server side with `resolve_data_request`.
     * @param {boolean} [options.silent=true]
     */
    async fetchStoreData(name, params, { requestData = false, silent = true } = {}) {
        /** @type {import("models").DataResponse} */
        const dataRequest = this.DataResponse.createRequest();
        dataRequest._autoResolve = !requestData;
        this.fetchParams.push([name, params, dataRequest]);
        this.fetchSilent = this.fetchSilent && silent;
        this._fetchStoreDataDebounced();
        return dataRequest._resultResolvers.promise;
    }

    /**
     * Initialize the store by fetching the required data for the messaging system.
     * Override to add data to be fetched. Do not call directly: use `ensureInitialized`
     * to ensure the store is only initialized once.
     */
    initialize() {
        this.fetchStoreData("init_messaging").then(() => {
            this._resolveIsReady();
        });
    }

    /**
     * Called after the store is fully set up. Override to add listeners or set default field values.
     * This avoids issues with the dummy store created during setup, which would cause computes to
     * crash and listeners to be registered twice.
     */
    onStarted() {
        this.isOdooWhiteTheme = cookie.get("color_scheme") !== "dark";
        navigator.serviceWorker?.addEventListener("message", ({ data = {} }) => {
            const { type, payload } = data;
            if (type === "notification-display-request") {
                const { correlationId, model, res_id, message_id, pushType } = payload;
                const thread = this["mail.thread"].get({ model, id: res_id });
                let isTabFocused;
                try {
                    isTabFocused = parent.document.hasFocus();
                } catch {
                    // assumes tab not focused: parent.document from iframe triggers CORS error
                }
                // a displayed chatter updates the reactions live, but not the messages
                const isThreadDisplayed =
                    thread?.channel?.isDisplayed ||
                    (pushType === "REACTION" && thread?.displayedChatterCounter > 0);
                // a reaction is on a message of the user, which always counts as seen
                const isMessageSeen =
                    pushType !== "REACTION" &&
                    (model === "discuss.channel"
                        ? thread?.channel?.self_member_id?.seen_message_id?.id >= message_id
                        : thread?.messages.some((m) => m.id === message_id) ||
                          this["mail.message"].get(message_id)?.needaction === false);
                if (
                    this.self_user?.im_status === "busy" ||
                    (isTabFocused && isThreadDisplayed) ||
                    isMessageSeen
                ) {
                    navigator.serviceWorker.controller?.postMessage({
                        type: "notification-display-response",
                        payload: { correlationId },
                    });
                }
            }
            if (type === "notification-displayed") {
                this.onPushNotificationDisplayed(payload);
            }
        });
    }

    /**
     * Create a cacheable version of the `fetchStoreData` method. The result of the
     * request is cached once acquired. In case of failure, the promise is
     * rejected and the cache is reset allowing to retry the request when
     * calling the function again.
     *
     * @param {string} name
     * @param {*} params Parameters to pass to the `fetchStoreData` method or a function
     * that evaluates to those parameters.
     * @returns {{
     *      fetch: () => ReturnType<Store["fetchStoreData"]>,
     *      status: "not_fetched"|"fetching"|"fetched"
     * }}
     */
    makeCachedFetchData(name, params) {
        let promWithResolvers = null;
        const r = proxy({
            status: "not_fetched",
            fetch: () => {
                if (["fetching", "fetched"].includes(r.status)) {
                    return promWithResolvers.promise;
                }
                r.status = "fetching";
                promWithResolvers = Promise.withResolvers();
                this.fetchStoreData(name, typeof params === "function" ? params() : params).then(
                    (result) => {
                        r.status = "fetched";
                        promWithResolvers.resolve(result);
                    },
                    (error) => {
                        r.status = "not_fetched";
                        promWithResolvers.reject(error);
                    }
                );
                return promWithResolvers.promise;
            },
        });
        return r;
    }

    _flushFetchStoreData() {
        const fetchParams = this.fetchParams;
        this._fetchStoreDataRpc(
            fetchParams.map(([name, params, dataRequest]) => {
                if (dataRequest._autoResolve) {
                    /**
                     * Auto-resolve requests don't need to pass any data request id as the server is
                     * expected to not return anything specific for them. It would work if id are
                     * given but it's more bytes on the network and more noise in the logs/tests.
                     */
                    if (params !== undefined) {
                        return [name, params];
                    } else {
                        // In a similar reasoning, also remove empty params.
                        return name;
                    }
                } else {
                    return [name, params, dataRequest.id];
                }
            })
        ).then(
            (data) => {
                this.insert(data);
                for (const [, , dataRequest] of fetchParams) {
                    if (dataRequest._autoResolve) {
                        dataRequest._resolve = true;
                    }
                }
            },
            (error) => {
                for (const [, , dataRequest] of fetchParams) {
                    dataRequest._resultResolvers.reject(error);
                }
            }
        );
        this.fetchParams = [];
        this.fetchSilent = true;
    }

    _fetchStoreDataRpc(fetchParams) {
        return rpc(
            "/mail/store",
            { fetch_params: fetchParams, context: user.context },
            { silent: this.fetchSilent }
        );
    }

    async requestStartMeeting() {
        const rtc = this.env.services["discuss.rtc"];
        if (rtc.channel) {
            const hasConfirmed = await rtc.askCallSwitchConfirmation({
                confirmIcon: "videocam",
                confirmLabel: _t("Start Meeting"),
                description: _t(
                    "You will leave the ongoing call and automatically join the new meeting."
                ),
                message: _t("Start a new Meeting?"),
                title: _t("New Meeting Confirmation"),
            });
            if (!hasConfirmed) {
                return;
            }
        }
        await this.startMeeting();
    }

    async startMeeting() {
        const localizedDatetime = this.store.self?.tz
            ? DateTime.now().setZone(this.store.self?.tz)
            : DateTime.now().toLocal();
        const formatDate = localizedDatetime.toLocaleString({ month: "short", day: "numeric" });
        /** @type {import("models").DiscussChannel} */
        const channel = await this.createGroupChat({
            name: _t("Meeting, %(date)s", { date: formatDate }),
            default_display_mode: "video_full_screen",
            users_to: [this.self_user.id],
        });
        await this.chatHub.initPromise;
        channel.chatWindow?.update({ autofocus: 0 });
        await this.env.services["discuss.rtc"].startMeetingCall(channel, { fullscreen: true });
    }

    handleClickOnLink(ev, thread, message) {
        const link = ev.composedPath()[0].closest("a");
        if (!link) {
            return;
        }
        const model = link.dataset.oeModel;
        const id = Number(link.dataset.oeId);
        if (link.classList.contains("o_channel_redirect") && model && id) {
            ev.preventDefault();
            this["mail.thread"].getOrFetch({ model, id }).then((thread) => {
                if (thread) {
                    thread.open({ focus: true, asSideChannel: true });
                } else {
                    this.notification.add(_t("This thread is no longer available."), {
                        type: "danger",
                    });
                }
            });
            return true;
        } else if (link.classList.contains("o_mail_redirect") && id) {
            ev.preventDefault();
            this.onClickPartnerMention(link, message);
            return true;
        } else if (link.classList.contains("o_message_redirect")) {
            const message = this["mail.message"].get(id);
            const targetThread = message?.thread;
            const showAccessError = () =>
                this.notification.add(_t("This conversation isn’t available."), {
                    type: "danger",
                });
            if (targetThread) {
                targetThread.checkReadAccess().then((hasAccess) => {
                    if (hasAccess) {
                        targetThread.highlightMessage = message;
                        let isOpen = targetThread.eq(thread);
                        if (!isOpen) {
                            isOpen = targetThread.open({
                                focus: true,
                                swapOpened: false,
                                asSideChannel: true,
                            });
                        }
                        if (!isOpen) {
                            window.open(link.href);
                        }
                    } else {
                        if (this.self_user) {
                            showAccessError();
                        } else {
                            window.open(link.href);
                        }
                    }
                });
                ev.preventDefault();
                return true;
            } else if (link.getAttribute("href")?.startsWith(getOrigin())) {
                showAccessError();
                ev.preventDefault();
                return true;
            }
        } else if (
            this.ui.isSmall() &&
            ev.target.closest(".o-mail-ChatWindow") &&
            link.href &&
            (model || !link.getAttribute("href").startsWith("#"))
        ) {
            let url;
            try {
                url = new URL(link.href);
            } catch {
                // Ignore invalid URLs
                return false;
            }
            if (location.host === url.host && location.pathname.startsWith("/odoo")) {
                this.ChatWindow.get({ channel: thread.channel })?.fold();
            }
        }
        return false;
    }

    setup() {
        super.setup();
        this._fetchStoreDataDebounced = debounce(
            this._flushFetchStoreData,
            Store.FETCH_DATA_DEBOUNCE_DELAY
        );
        this.onChange(
            () => [this.unpostedMessages.length > 0],
            (hasUnpostedMessages) => {
                if (!hasUnpostedMessages) {
                    return;
                }
                // only while needed, since Firefox then keeps the page out of the bfcache
                const onBeforeUnload = (ev) => ev.preventDefault();
                window.addEventListener("beforeunload", onBeforeUnload);
                return () => window.removeEventListener("beforeunload", onBeforeUnload);
            },
            { immediate: true }
        );
    }

    onPushNotificationDisplayed(payload) {
        if (["mail.thread", "discuss.channel"].includes(payload.model)) {
            this.env.services["mail.out_of_focus"]._playSound();
        }
    }

    /**
     * Search and fetch for a partner with a given user or partner id.
     * @param {Object} param0
     * @param {number} param0.userId
     * @param {number} param0.partnerId
     */
    async getChat({ userId, partnerId }) {
        let partner;
        if (userId) {
            const user = await this["res.users"].getOrFetch(userId, ["partner_id"]);
            if (!user?.partner_id) {
                this.notification.add(_t("You can only chat with existing users."), {
                    type: "warning",
                });
                return;
            }
            partner = user.partner_id;
        } else if (partnerId) {
            partner = await this["res.partner"].getOrFetch(partnerId, ["main_user_id"]);
            if (!partner?.main_user_id) {
                this.notification.add(
                    _t("You can only chat with partners that have a dedicated user."),
                    { type: "info" }
                );
                return;
            }
        }
        if (!partner) {
            return;
        }
        let chat = partner.searchChat();
        if (!chat?.self_member_id?.is_pinned) {
            chat = await this.joinChat(partner.id);
        }
        if (!chat) {
            this.notification.add(
                _t("An unexpected error occurred during the creation of the chat."),
                { type: "warning" }
            );
            return;
        }
        return chat;
    }

    fillPartnersMentionToken(postData) {
        postData.partner_ids_mention_token ||= {};
        for (const pid of [...postData.partner_ids, ...(postData.partner_cc_ids || [])]) {
            const partner = this["res.partner"].get(pid);
            if (partner?.mention_token) {
                postData.partner_ids_mention_token[pid] = partner.mention_token;
            }
        }
    }

    /** @returns {number} */
    getLastMessageId() {
        return this["mail.message"].records
            .values()
            .reduce((lastMessageId, message) => Math.max(lastMessageId, message.id), 0);
    }

    handleValidChannelMention(channelLinks) {
        for (const linkEl of channelLinks.filter(
            (el) => !el.querySelector("[data-icon='forum'], [data-icon='tag']")
        )) {
            const text = linkEl.textContent.substring(1); // remove '#' prefix
            const icon = linkEl.classList.contains("o_channel_redirect_asThread") ? "forum" : "tag";
            const iconEl = renderToElement("mail.Message.mentionedChannelIcon", { icon });
            linkEl.replaceChildren(iconEl);
            linkEl.insertAdjacentText("beforeend", ` ${text}`);
        }
    }

    /** @param {HTMLElement} rootEl */
    renderPartnerMentions(rootEl) {
        for (const mentionEl of rootEl.querySelectorAll(PARTNER_MENTION_SELECTOR)) {
            const partnerId = Number(mentionEl.dataset.oeId);
            if (mentionEl.dataset.oeModel !== "res.partner" || !partnerId) {
                continue;
            }
            const partner = this["res.partner"].get(partnerId);
            // only internal users can read the avatar of a partner without its token
            const canReadAvatar =
                this.self_user?.share === false || partner?.avatar_128_access_token;
            renderPartnerMention(
                mentionEl,
                canReadAvatar
                    ? partner?.avatarUrl ?? imageUrl("res.partner", partnerId, "avatar_128")
                    : undefined
            );
        }
    }

    /**
     * Texts that mention the given partner in a message posted on the given thread.
     *
     * @param {import("models").ResPartner} partner
     * @param {import("models").Thread} [thread]
     */
    getPartnerMentionTexts(partner, thread) {
        const name = getPartnerMentionName(partner, thread);
        const email = partner.displayEmail;
        return [name && `@${name}`, email && `@${email}`].filter(Boolean);
    }

    getMentionsFromText(body, { mentionedPartners = [], mentionedRoles = [], thread } = {}) {
        const validMentions = {};
        const segments = isMarkup(body)
            ? Array.from(
                  createDocumentFragmentFromContent(body).querySelectorAll("a"),
                  (a) => a.textContent
              )
            : [body];
        // Longest mention text first, so e.g. "@John" inside "@John Doe" isn't kept.
        const mentionTexts = (partner) => this.getPartnerMentionTexts(partner, thread);
        const remaining = [...segments];
        const kept = new Set(
            [...mentionedPartners]
                .sort(
                    (p1, p2) =>
                        Math.max(0, ...mentionTexts(p2).map((text) => text.length)) -
                        Math.max(0, ...mentionTexts(p1).map((text) => text.length))
                )
                .filter((partner) =>
                    mentionTexts(partner).some((text) => {
                        const i = remaining.findIndex((segment) => segment.includes(text));
                        if (i === -1) {
                            return false;
                        }
                        remaining[i] = remaining[i].replace(text, " ".repeat(text.length));
                        return true;
                    })
                )
        );
        validMentions.partners = mentionedPartners.filter((partner) => kept.has(partner));
        validMentions.roles = mentionedRoles.filter((role) =>
            segments.some((segment) => segment.includes(`@${role.name}`))
        );
        validMentions.specialMentions = this.specialMentions
            .filter((special) => segments.some((segment) => segment.includes(`@${special.label}`)))
            .map((special) => special.label);
        return validMentions;
    }

    /**
     * Get the parameters to pass to the message post route.
     */
    async getMessagePostParams({ body, postData, thread }) {
        const {
            attachments,
            cannedResponseIds,
            emailAddSignature,
            isCcEnabled,
            isNote,
            mentionedPartners,
            mentionedRoles,
            subject,
        } = postData;
        const subtype = isNote ? "mail.mt_note" : "mail.mt_comment";
        const validMentions = this.getMentionsFromText(body, {
            mentionedPartners,
            mentionedRoles,
            thread,
        });
        postData = {
            body: await generateEmojisOnHtml(body),
            email_add_signature: emailAddSignature,
            message_type: "comment",
            partner_cc_emails: [],
            partner_cc_ids: [],
            partner_emails: [],
            partner_ids: validMentions?.partners.map((partner) => partner.id) ?? [],
            role_ids: validMentions?.roles.map((role) => role.id) ?? [],
            subtype_xmlid: subtype,
            subject,
        };
        if (!isNote) {
            for (const recipient of [
                ...thread.suggestedRecipients,
                ...thread.additionalRecipients,
            ]) {
                if (!isCcEnabled && recipient.recipient_type === "cc") {
                    continue;
                }
                if (recipient.partner_id) {
                    if (recipient.recipient_type === "cc") {
                        postData.partner_cc_ids.push(recipient.partner_id);
                    } else {
                        postData.partner_ids.push(recipient.partner_id);
                    }
                } else {
                    if (recipient.recipient_type === "cc") {
                        postData.partner_cc_emails.push(recipient.email);
                    } else {
                        postData.partner_emails.push(recipient.email);
                    }
                }
            }
        }
        this.fillPartnersMentionToken(postData);
        if (attachments.length) {
            postData.attachment_ids = attachments.map(({ id }) => id);
        }
        if (thread.channel && validMentions?.specialMentions.length) {
            postData.special_mentions = validMentions.specialMentions;
        }
        if (attachments.length) {
            postData.attachment_tokens = attachments.map(
                (attachment) => attachment.ownership_token
            );
        }
        // Clean empty fields
        for (const field of [
            "partner_ids",
            "partner_ids_mention_token",
            "partner_cc_ids",
            "partner_emails",
            "partner_cc_emails",
            "role_ids",
        ]) {
            if (
                Object.prototype.hasOwnProperty.call(postData, field) &&
                !Object.keys(postData[field]).length
            ) {
                delete postData[field];
            }
        }
        const params = {
            // Changed in 18.2+: finally get rid of autofollow, following should be done manually
            post_data: postData,
            thread_id: thread.id,
            thread_model: thread.model,
        };
        if (cannedResponseIds?.length) {
            params.canned_response_ids = cannedResponseIds;
        }
        return params;
    }

    /**
     * Delete the given attachments in a single query.
     * Uploading attachments are cancelled.
     *
     * @param {import("models").Attachment[]} attachments
     * @param {Object} [options]
     * @param {boolean} [options.keepOnMessages=false] only remove the
     *  attachments posted on a message from their thread, keeping them on that
     *  message: trimming the attachment list of a record is not meant to edit
     *  the messages of that record.
     */
    async removeAttachments(attachments, { keepOnMessages = false } = {}) {
        const uploadService = this.env.services["mail.attachment_upload"];
        const uploading = [];
        if (uploadService) {
            for (const att of attachments) {
                if (uploadService.uploadingAttachmentIds.has(att.id)) {
                    uploading.push(att);
                }
            }
            if (uploading.length) {
                uploadService.cancelUploads(uploading);
            }
            uploadService.forgetFailedUploads(attachments.filter(({ uploadError }) => uploadError));
        }
        const stored = attachments.filter(({ id }) => id > 0);
        let keptIds = [];
        if (stored.length) {
            try {
                const { kept_attachment_ids } = await rpc("/mail/attachment/delete", {
                    access_token_by_attachment_id: Object.fromEntries(
                        stored.map(({ id, ownership_token }) => [id, ownership_token ?? null])
                    ),
                    keep_on_messages: keepOnMessages,
                });
                keptIds = kept_attachment_ids;
            } catch (error) {
                if (
                    error instanceof RPCError &&
                    error.exceptionName === "werkzeug.exceptions.NotFound"
                ) {
                    this.notification.add(_t("Attachment not found"), { type: "danger" });
                    // The server notifies the missing ones on the bus, which pages like portal
                    // don't start, so a single attachment (the missing one) is removed here.
                    // With several, the client can't tell which are missing: the bus removes them.
                    if (stored.length > 1) {
                        return;
                    }
                } else {
                    throw error;
                }
            }
        }
        for (const attachment of attachments) {
            if (keptIds.includes(attachment.id)) {
                attachment.thread = undefined; // only leaves the attachment list of the thread
            } else {
                attachment.delete();
            }
        }
    }

    getNextTemporaryId() {
        const lastMessageId = this.getLastMessageId();
        if (prevLastMessageId === lastMessageId) {
            temporaryIdOffset += 0.01;
        } else {
            prevLastMessageId = lastMessageId;
            temporaryIdOffset = 0.01;
        }
        return lastMessageId + temporaryIdOffset;
    }

    async joinChat(id, forceOpen = false) {
        const { channel } = await this.fetchStoreData(
            "/discuss/get_or_create_chat",
            { partners_to: [id] },
            { requestData: true }
        );
        if (forceOpen) {
            channel.open({ focus: true });
        }
        return channel;
    }

    async openChat(person) {
        const chat = await this.getChat(person);
        chat?.open({ focus: true });
    }

    /** @param {HTMLAnchorElement} link - Clicked mention. */
    onClickPartnerMention(link) {
        this.openChat({ partnerId: Number(link.dataset.oeId) });
    }

    /**
     * @param {string} searchTerm
     * @param {Thread} thread
     * @param {number} before
     * @param {string|undefined} search_filter
     */
    async searchMessagesInThread(searchTerm, thread, before, search_filter) {
        const { messages } = await this.fetchStoreData(
            thread.getFetchRoute(),
            {
                ...thread.getFetchParams(),
                fetch_params: {
                    search_filter,
                    search_term: searchTerm,
                    before,
                    // one extra message to know whether there are more results
                    limit: this.FETCH_LIMIT + 1,
                },
            },
            { requestData: true }
        );
        return {
            loadMore: messages.length > this.FETCH_LIMIT,
            messages: messages.slice(0, this.FETCH_LIMIT),
        };
    }

    /**
     * @param {Array<import("models").ResPartner|SpecialMention>} partners
     * @param {string} [searchTerm]
     * @param {import("models").Thread} [thread]
     */
    sortPartnerSuggestions(partners, searchTerm = "", thread = undefined) {
        const cleanedSearchTerm = normalize(searchTerm);
        const compareFunctions = partnerCompareRegistry.getAll();
        const context = this.sortPartnerSuggestionsContext(thread);
        return partners.sort((p1, p2) => {
            if (p1.isSpecial || p2.isSpecial) {
                return 0;
            }
            for (const fn of compareFunctions) {
                const result = fn(p1, p2, {
                    store: this,
                    searchTerm: cleanedSearchTerm,
                    thread,
                    context,
                });
                if (result !== undefined) {
                    return result;
                }
            }
            return 0;
        });
    }

    /** @param {import("models").Thread} [thread] the thread from which the suggestions are triggered */
    sortPartnerSuggestionsContext(thread) {
        const followerPartnerIds = new Set(
            [...(thread?.followers ?? []), thread?.selfFollower]
                .filter((follower) => follower?.partner_id)
                .map((follower) => follower.partner_id.id)
        );
        const latestMessageIdByAuthorId = new Map();
        for (const { author_id, id } of thread?.messages || []) {
            if (author_id && !latestMessageIdByAuthorId.has(author_id.id)) {
                latestMessageIdByAuthorId.set(author_id.id, id);
            }
        }
        return { followerPartnerIds, latestMessageIdByAuthorId };
    }
}
Store.register();

export class StorePlugin extends Plugin {
    /**
     * The store still reads legacy services from `env.services` while it starts: start it after
     * the legacy services (see `LegacyServiceStarterPlugin`).
     */
    static sequence = 110;

    /**
     * Consumers get the store itself, so that `usePlugin(StorePlugin)` can replace
     * `useService("mail.store")` as is.
     *
     * @param {StorePlugin} self
     * @returns {import("models").Store}
     */
    static scoped(self) {
        return self.store;
    }

    /** @private */
    env = useEnv();
    debugMode = usePlugin(DebugModePlugin);
    popover = usePlugin(PopoverPlugin);
    ui = usePlugin(UIPlugin);
    dialog = usePlugin(DialogPlugin);
    bus = usePlugin(BusPlugin);
    multiTab = usePlugin(MultiTabPlugin);
    notification = usePlugin(NotificationPlugin);
    orm = usePlugin(ORM);
    soundEffects = usePlugin(SoundEffectsPlugin);
    imStatus = usePlugin(ImStatusPlugin);
    presence = usePlugin(PresencePlugin);

    setup() {
        /** @type {import("models").Store} */
        this.store = makeStore(this.env);
        this.store.ui = this.ui;
        this.store.dialog = this.dialog;
        this.store.bus = this.bus;
        this.store.multiTab = this.multiTab;
        this.store.notification = this.notification;
        this.store.orm = this.orm;
        this.store.soundEffects = this.soundEffects;
        this.store.imStatus = this.imStatus;
        this.store.presence = this.presence;
        this.store.insert(session.storeData);
        /**
         * Add a default for `self` because in livechat there could be no user and no guest yet
         * (both undefined at init), but some parts of the code that loosely depend on this value
         * will still be executed immediately. Providing a dummy default is enough to avoid
         * crashes, the actual value being filled at livechat init when it is necessary.
         */
        this.store.self_guest ??= { id: -1 };
        this.store.debugMode = this.debugMode;
        this.store.popover = this.popover;
        this.store.onStarted();
    }
}

services.add(StorePlugin);

/**
 * -----------------------------------------------------------------------------
 * @todo owl3 migration
 * temporary - to remove when all use of the mail.store service are removed
 * -----------------------------------------------------------------------------
 */
export const storeService = {
    // "bus_service" only makes the store start after "action", which computes read once.
    dependencies: ["bus_service", "discuss.upgrade"],
    /**
     * @returns {import("models").Store}
     */
    start() {
        return usePlugin(StorePlugin);
    },
};

registry.category("services").add("mail.store", storeService);
