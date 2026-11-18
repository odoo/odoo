import { Component, computed, onMounted, t, useProps } from "@odoo/owl";

import { DropdownItem } from "@web/core/dropdown/dropdown_item";

/** Languages the visitor can have the messages of a live chat translated into. */
export class LivechatTranslationMenu extends Component {
    static components = { DropdownItem };
    /** @see PanelDefinition: a list of choices, opening in a dropdown of its action by default */
    static menu = true;
    static template = "im_livechat.LivechatTranslationMenu";
    props = useProps({ close: t.function().optional(), thread: t.object() });

    setup() {
        super.setup();
        /** Code of the checked language, none when the original messages are shown. */
        this.selectedLang = computed(() => {
            const thread = this.props.thread;
            return thread.shouldTranslateNewMessages && thread.translationTargetLangName()
                ? thread.translationTargetLang()
                : undefined;
        });
        /** Languages listed below the checked one, which is pinned under "View Original". */
        this.otherLanguages = computed(() =>
            this.props.thread.store.translationLanguages.filter(
                ([code]) => code !== this.selectedLang()
            )
        );
        onMounted(() => this.props.thread.store.loadTranslationLanguages());
    }
}
