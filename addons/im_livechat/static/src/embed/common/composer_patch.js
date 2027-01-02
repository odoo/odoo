import { Composer } from "@mail/core/common/composer";

import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";

import { onWillUnmount } from "@odoo/owl";

patch(Composer.prototype, {
    setup() {
        super.setup();
        const { thread } = this;
        const { composer } = this.props;
        onWillUnmount(() => {
            const newComposer = thread?.persistedThread?.composer;
            if (!newComposer || thread.exists()) {
                return;
            }
            if (composer.composerText !== newComposer.composerText) {
                newComposer.composerText = composer.composerText;
                Object.assign(newComposer.selection, composer.selection);
            }
            this.clear();
        });
    },

    get placeholder() {
        if (this.thread?.channel_type !== "livechat") {
            return super.placeholder;
        }
        return _t("Say something...");
    },
});
