import { ChatWindow } from "@mail/core/common/chat_window_model";

import { patch } from "@web/core/utils/patch";

/** @type {import("models").ChatWindow} */
const chatWindowPatch = {
    setup() {
        super.setup(...arguments);
        /** @type {PromiseWithResolvers<boolean>} */
        this.confirmCloseResolver = null;
        /** @type {PromiseWithResolvers<void>} */
        this.feedbackDoneResolver = null;
    },
    async _canClose() {
        if (!this.exists() || this.channel?.channel_type !== "livechat") {
            return super._canClose(...arguments);
        }
        if (
            !this.channel.livechatShouldAskLeaveConfirmation ||
            this.confirmCloseResolver ||
            this.feedbackDoneResolver
        ) {
            this.confirmCloseResolver = null;
            return true;
        }
        if (!this.isOpen) {
            this.open();
        }
        this.confirmCloseResolver = Promise.withResolvers();
        return this.confirmCloseResolver.promise.finally(() => (this.confirmCloseResolver = null));
    },
    async _onBeforeClose() {
        const canClose = await super._onBeforeClose(...arguments);
        if (!this.exists() || this.channel?.channel_type !== "livechat") {
            return canClose;
        }
        if (this.channel.livechatVisitorMember?.persona?.notEq(this.store.self)) {
            await this.channel.leaveChannelRpc();
        } else if (
            canClose &&
            !this.channel.isTransient &&
            !this.channel.livechat_end_dt &&
            this.channel.self_member_id?.livechat_member_type === "visitor"
        ) {
            // Closing the chat window ends the session for its visitor, on
            // every surface (live chat widget, Discuss on small screens).
            await this.channel.endLivechatAsVisitor();
        }
        return canClose;
    },
};
patch(ChatWindow.prototype, chatWindowPatch);
