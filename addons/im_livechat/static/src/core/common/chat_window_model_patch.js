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
    /** @type {ChatWindow["_canClose"]} */
    async _canClose({ back } = {}) {
        if (!this.exists() || this.channel?.channel_type !== "livechat") {
            return super._canClose(...arguments);
        }
        if (
            back ||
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
    /** @type {ChatWindow["_onBeforeClose"]} */
    async _onBeforeClose({ back } = {}) {
        const canClose = await super._onBeforeClose(...arguments);
        if (
            !back &&
            this.exists() &&
            this.channel?.channel_type === "livechat" &&
            this.channel.livechatVisitorMember?.persona?.notEq(this.store.self)
        ) {
            await this.channel.leaveChannelRpc();
        }
        return canClose;
    },
};
patch(ChatWindow.prototype, chatWindowPatch);
