import { expirableStorage } from "@im_livechat/core/common/expirable_storage";

import { proxy } from "@odoo/owl";

import { location } from "@web/core/browser/browser";
import { rpc } from "@web/core/network/rpc";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { session } from "@web/session";
import { canLoadLivechat, GUEST_TOKEN_STORAGE_KEY } from "@im_livechat/embed/common/misc";

const OPERATOR_STORAGE_KEY = "im_livechat_previous_operator";

export class LivechatService {
    initialized = false;

    constructor(env, services) {
        this.setup(env, services);
    }

    /**
     * @param {import("@web/env").OdooEnv} env
     * @param {{
     * bus_service: ReturnType<typeof import("@bus/services/bus_plugin").busService.start>,
     * "mail.store": import("@mail/core/common/store_plugin").Store
     * }} services
     */
    setup(env, services) {
        this.env = env;
        this.busService = services.bus_service;
        this.store = services["mail.store"];
        this.notificationService = this.store.notification;
        this.initializedPromise = new Promise((r) => (this._resolveInitializedPromise = r));
        expirableStorage.onChange(
            GUEST_TOKEN_STORAGE_KEY,
            (value) => (this.store.guest_token = value)
        );
        this.store.guest_token = expirableStorage.getItem(GUEST_TOKEN_STORAGE_KEY);
        this.store.onChange(
            () => [this.store.guest_token],
            (guestToken) => {
                if (!guestToken) {
                    expirableStorage.removeItem(GUEST_TOKEN_STORAGE_KEY);
                    return;
                }
                expirableStorage.setItem(GUEST_TOKEN_STORAGE_KEY, guestToken);
                const channel = `mail.guest_${guestToken}`;
                this.busService.addChannel(channel);
                return () => this.busService.deleteChannel(channel);
            },
            { immediate: true }
        );
        if (this.store.guest_token) {
            this.store.ensureInitialized();
        }
    }

    async initialize() {
        this.store.fetchStoreData("init_livechat", this.options.channel_id).then(() => {
            this.store.rtc.start();
            this._resolveInitializedPromise();
            this.openChannelFromUrl();
        });
        if (this.options.chatbot_test_store) {
            await this.store.chatHub.initPromise;
            this.store.insert(this.options.chatbot_test_store);
        }
    }

    /**
     * Open a new live chat thread.
     *
     * @returns {Promise<import("models").Thread|undefined>}
     */
    async open(options = {}) {
        const channel = await this._createChannel({ persist: false, options });
        await channel?.openChatWindow({ focus: true });
    }

    /**
     * Open the live chat given by the `livechat_channel_id` URL parameter, as
     * linked from Discuss to continue a conversation that only the widget can
     * handle (e.g. a running chatbot). The channel is fetched with the rights of
     * the current user: nothing opens unless they are its visitor.
     */
    async openChannelFromUrl() {
        const channelId = parseInt(
            new URLSearchParams(location.search).get("livechat_channel_id"),
            10
        );
        if (!channelId || !this.store.self_user) {
            return;
        }
        await this.store.chatHub.initPromise;
        await this.store.fetchChannel(channelId);
        const channel = this.store["discuss.channel"].get(channelId);
        if (
            channel?.channel_type === "livechat" &&
            channel.self_member_id?.livechat_member_type === "visitor"
        ) {
            await channel.openChatWindow({ focus: true });
        }
    }

    /**
     * Persist the livechat thread if it is not done yet and swap it with the
     * temporary thread.
     *
     * @returns {Promise<import("models").Thread|undefined>}
     */
    async persist(thread) {
        if (!thread.isTransient) {
            return thread;
        }
        if (this._persistResolvers) {
            return this._persistResolvers.promise;
        }
        this._persistResolvers = Promise.withResolvers();
        try {
            const temporaryThread = thread;
            const savedChannel = await this._createChannel({ originThread: thread, persist: true });
            if (!savedChannel) {
                temporaryThread.channel.chatWindow?.close();
                this._persistResolvers.resolve(savedChannel);
                return;
            }
            savedChannel.fetchNewMessages();
            this.env.services["mail.store"].ensureInitialized();
            savedChannel.readyToSwapPromise.then(() => {
                if (!savedChannel?.exists()) {
                    return;
                }
                // Do not load unread messages: new messages were loaded to avoid
                // flickering, we do not want another load that would result in the
                // same issue.
                savedChannel.scrollUnread = false;
                temporaryThread.channel?.chatWindow?.close();
                savedChannel.openChatWindow({ focus: true });
            });
            this._persistResolvers.resolve(savedChannel);
            return savedChannel;
        } catch (error) {
            this._persistResolvers.reject(error);
            throw error;
        } finally {
            this._persistResolvers = null;
        }
    }

    /**
     * @param {object} param0
     * @param {boolean} param0.notifyServer Whether to call the `visitor_leave_session` route.
     */
    async leave(thread) {
        await rpc("/im_livechat/visitor_leave_session", { channel_id: thread.id });
    }

    /**
     * @param {object} param0
     * @param {boolean} [param0.persist=false]
     * @param {import("models").Thread} [param0.originThread]
     * @returns {Promise<import("models").Thread>}
     */
    async _createChannel({ originThread, persist = false, options = {} }) {
        const { bus_info, store_data, channel_id } = await rpc(
            "/im_livechat/get_session",
            {
                channel_id: options.channel_id ?? this.options.channel_id,
                previous_operator_id: expirableStorage.getItem(OPERATOR_STORAGE_KEY),
                chatbot_script_id:
                    originThread?.channel?.chatbot?.script.id ??
                    this.store.livechat_rule?.chatbot_script_id?.id,
                persisted: options.persist ?? persist,
                ...this.getSessionExtraParams(originThread, options),
            },
            { silent: true }
        );
        session.bus_info = bus_info;
        if (!channel_id) {
            this.notificationService.add(_t("No available collaborator, please try again later."));
            return;
        }
        this.store.insert(store_data);
        const channel = this.store["discuss.channel"].get(channel_id);
        const ONE_DAY_TTL = 60 * 60 * 24;
        // The channel has just been created and only has one agent member
        const agent = channel.livechat_channel_member_history_ids.find(
            (member) => member.livechat_member_type === "agent"
        );
        if (agent?.partner_id) {
            expirableStorage.setItem(
                "im_livechat_previous_operator",
                agent.partner_id.id,
                ONE_DAY_TTL * 7
            );
        }
        return channel;
    }

    getSessionExtraParams(thread, options) {
        return {};
    }

    get options() {
        return session.livechatData?.options ?? {};
    }
}

export const livechatService = {
    dependencies: ["bus_service", "mail.store"],
    start(env, services) {
        const livechat = proxy(new LivechatService(env, services));
        if (canLoadLivechat()) {
            livechat.initialize();
        }
        return livechat;
    },
};
registry.category("services").add("im_livechat.livechat", livechatService);
