import { ChatWindow } from "@mail/core/common/chat_window_model";

import { patch } from "@web/core/utils/patch";

/** @type {import("models").ChatWindow} */
const chatWindowModelPatch = {
    async _onBeforeClose() {
        // Ending the session as its visitor is done by the common patch.
        const canClose = await super._onBeforeClose(...arguments);
        if (
            !this.exists() ||
            this.channel.isTransient ||
            this.channel.self_member_id?.livechat_member_type !== "visitor" ||
            this.channel.livechat_rating ||
            this.feedbackDoneResolver ||
            !canClose
        ) {
            return canClose;
        }
        this.feedbackDoneResolver = Promise.withResolvers();
        return await this.feedbackDoneResolver.promise.finally(
            () => (this.feedbackDoneResolver = null)
        );
    },
};
patch(ChatWindow.prototype, chatWindowModelPatch);
