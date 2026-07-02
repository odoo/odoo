import { Store } from "@mail/core/common/store_plugin";
import { fields } from "@mail/model/export";

import { patch } from "@web/core/utils/patch";

/** @type {import("models").Store} */
const storePatch = {
    setup() {
        super.setup(...arguments);
        this.activeVisitorLivechats = fields.Many("discuss.channel", {
            inverse: "storeAsActiveVisitorLivechats",
        });
        /** @type {boolean|undefined} */
        this.can_download_transcript = undefined;
        /** @type {string|null} */
        this.guest_token = null;
        this.has_access_livechat = false;
        this.livechat_available = false;
        this.livechat_rule = fields.One("im_livechat.channel.rule");
        this.translationLanguagesRequested = false;
    },
    async loadTranslationLanguages() {
        if (this.translationLanguagesRequested) {
            return;
        }
        this.translationLanguagesRequested = true;
        try {
            await this.fetchStoreData("/mail/message/translate/languages");
        } finally {
            // a failed request is made again the next time the languages are shown
            this.translationLanguagesRequested = this.translationLanguages.length > 0;
        }
    },
};
patch(Store.prototype, storePatch);
