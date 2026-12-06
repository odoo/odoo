import { DiscussChannel } from "@mail/discuss/core/common/discuss_channel_model";

import { patch } from "@web/core/utils/patch";

/** @type {import("models").DiscussChannel} */
const discussChannelPatch = {
    setup() {
        super.setup(...arguments);
        this.onChange(
            () => [this.hasActiveChatbot],
            function onChangeHasActiveChatbot(hasActiveChatbot) {
                if (!hasActiveChatbot) {
                    return;
                }
                this.isLoadedPromise.then(() => this.channel.chatbot.start());
                return () => this.isLoadedPromise.then(() => this.channel?.chatbot?.stop());
            },
            { immediate: true }
        );
    },
    computeLivechatWelcomeMessage() {
        if (!this.hasWelcomeMessage) {
            return undefined;
        }
        const livechatService = this.store.env.services["im_livechat.livechat"];
        return this.store["mail.message"].insert({
            id: -0.2 - this.id,
            body: livechatService.options.default_message,
            thread: this.thread,
            author_id: [...this.livechat_agent_history_ids, ...this.livechat_bot_history_ids].sort(
                (a, b) => a.id - b.id
            )[0]?.partner_id,
        });
    },
    get hasActiveChatbot() {
        return Boolean(
            this.channel?.chatbot &&
                !this.channel.chatbot.completed &&
                !this.channel.livechat_end_dt
        );
    },
    get hasWelcomeMessage() {
        return this.channel_type === "livechat" && !this.chatbot;
    },
    _onDeleteChatWindow() {
        if (this.isTransient && this.channel_type === "livechat") {
            this.delete();
        }
    },
    shouldNotifyMessageToUser() {
        return this.channel_type === "livechat" || super.shouldNotifyMessageToUser(...arguments);
    },
};
patch(DiscussChannel.prototype, discussChannelPatch);
