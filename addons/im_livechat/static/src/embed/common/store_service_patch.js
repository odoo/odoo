import { Store } from "@mail/core/common/store_plugin";

import { rpc } from "@web/core/network/rpc";
import { patch } from "@web/core/utils/patch";

/** @type {import("models").Store} */
const StorePatch = {
    async loadTranslationLanguages() {
        if (this.translationLanguagesRequested) {
            return;
        }
        this.translationLanguagesRequested = true;
        try {
            const result = await rpc("/mail/message/translate/languages");
            if (result?.languages) {
                this.translationDefaultLang = result.default_lang;
                this.translationLanguages = result.languages;
            }
        } finally {
            // a failed request is made again the next time the languages are shown
            this.translationLanguagesRequested = this.translationLanguages.length > 0;
        }
    },
};
patch(Store.prototype, StorePatch);
