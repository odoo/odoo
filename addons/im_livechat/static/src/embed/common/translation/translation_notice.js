import { LivechatTranslationMenu } from "@im_livechat/embed/common/translation/translation_menu";

import { Component, markup, onMounted, t, useProps } from "@odoo/owl";

import { Dropdown } from "@web/core/dropdown/dropdown";
import { _t } from "@web/core/l10n/translation";
import { formatList } from "@web/core/l10n/utils";

/** Languages spoken by the agents of a live chat, and the one its messages are translated into. */
export class LivechatTranslationNotice extends Component {
    static components = { Dropdown, LivechatTranslationMenu };
    static template = "im_livechat.LivechatTranslationNotice";
    props = useProps({ thread: t.object() });

    setup() {
        super.setup();
        onMounted(() => this.props.thread.store.loadTranslationLanguages());
    }

    agentLanguagesTexts() {
        const thread = this.props.thread;
        return thread.channel.livechat_agent_history_ids
            .filter((history) => history.partner_id && history.livechat_lang_codes.length)
            .map((history) =>
                _t("%(name)s speaks %(languages)s.", {
                    languages: formatList(this.languageNames(history.livechat_lang_codes), {
                        style: "standard-narrow",
                    }),
                    name: thread.getPersonaName(history.partner_id),
                })
            );
    }

    /**
     * Names of the given languages as the menu of languages shows them.
     *
     * @param {string[]} codes e.g. "fr_BE", "sr@latin"
     */
    languageNames(codes) {
        const nameByCode = Object.fromEntries(this.props.thread.store.translationLanguages);
        const displayNames = new Intl.DisplayNames(undefined, { type: "language" });
        const names = codes.map((code) => {
            const lang = code.split(/[_@]/)[0];
            return nameByCode[code.replace("_", "-")] ?? nameByCode[lang] ?? displayNames.of(lang);
        });
        return [...new Set(names)];
    }

    translatedIntoText() {
        const language = this.props.thread.translationTargetLangName();
        return _t("Messages you receive are translated into %(language)s", {
            language: markup`<span class="text-decoration-underline">${language}</span>`,
        });
    }
}
