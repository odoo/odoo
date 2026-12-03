import { Thread } from "@mail/core/common/thread_model";

import { patch } from "@web/core/utils/patch";

patch(Thread.prototype, {
    setup() {
        super.setup(...arguments);
        this._prevComposerDisabled = false;
        /** @type {string|undefined} language picked to translate into, such as "fr" or "zh-CN" */
        this.livechatTranslationLang = this.localStorage(undefined);
        /** @type {Promise<void>|undefined} */
        this.readyToSwapPromise = undefined;
        /** @type {((value: unknown) => void)|undefined} */
        this.resolveReadyToSwap = undefined;
    },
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
