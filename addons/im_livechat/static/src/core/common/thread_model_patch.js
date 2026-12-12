import { Thread } from "@mail/core/common/thread_model";

import { patch } from "@web/core/utils/patch";

patch(Thread.prototype, {
    /**
     * @override
     * @param {import("models").Persona} persona
     */
    getPersonaName(persona) {
        if (this.channel?.channel_type === "livechat" && persona?.user_livechat_username) {
            return persona.user_livechat_username;
        }
        return super.getPersonaName(persona);
    },
    async fetchMessages() {
        const messages = await super.fetchMessages(...arguments);
        if (this.shouldTranslateNewMessages) {
            for (const message of messages) {
                if (message.translationValue && !message.isSelfAuthored) {
                    message.showTranslation = true;
                }
            }
        }
        return messages;
    },
});
