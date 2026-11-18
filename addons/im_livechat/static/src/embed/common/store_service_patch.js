import { Store } from "@mail/core/common/store_plugin";

import { patch } from "@web/core/utils/patch";

/** @type {import("models").Store} */
const StorePatch = {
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
patch(Store.prototype, StorePatch);
