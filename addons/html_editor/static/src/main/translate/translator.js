import { rpc } from "@web/core/network/rpc";

export class Translator {
    constructor(id, name) {
        this.id = id;
        this.name = name;
    }

    /**
     * translate text to a given language, returns the translated text and
     * indicates if there was an error
     *
     * @param {String} originalText the text needs to be translated
     * @param {String} targetLang the destination language
     *
     * @returns {Object} { translatedText: String, isError: Boolean }
     */
    async translate(originalText, targetLang) {
        const translatedText = `Translated content`; // Placeholder for actual translation logic
        return {
            translatedText: translatedText,
            isError: false,
        };
    }
}

export class GoogleTranslator extends Translator {
    async translate(originalText, targetLang) {
        const protectedCallback = (content) => {
            delete this.pendingRpcPromise;
            return {
                translatedText: content.translated_text,
                isError: content.isError || false,
            };
        };
        const googleLanguageCode = targetLang.languageCode.replace("_", "-"); // Google Translate API expects language codes in the format "en-US"
        this.pendingRpcPromise = rpc(
            "/html_editor/google_translate",
            {
                originalText,
                targetLang: googleLanguageCode,
            },
            { silent: true }
        );
        return await this.pendingRpcPromise
            .then((content) => protectedCallback(content))
            .catch((error) =>
                protectedCallback({
                    translated_text: error.data?.message || error.message,
                    isError: true,
                })
            );
    }
}
