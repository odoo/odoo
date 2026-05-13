import { StorePlugin } from "@mail/core/common/store_plugin";
import { RoleColorPreviewMessage } from "@mail/views/web/fields/role_color_badge/role_color_preview_message";
import { RoleColorPreviewIframe } from "@mail/views/web/fields/role_color_badge/role_color_preview_iframe";

import { Component, onWillDestroy, types as t, usePlugin, useProps } from "@odoo/owl";

import { _t } from "@web/core/l10n/translation";

const { DateTime } = luxon;

/**
 * Previews a message of the current user, in the light and dark themes, with
 * their name in the given color.
 */
export class RoleColorPreview extends Component {
    static template = "mail.RoleColorPreview";
    static components = { RoleColorPreviewMessage, RoleColorPreviewIframe };

    props = useProps({ hexCode: t.signal(t.string()) });

    store = usePlugin(StorePlugin);
    themes = [
        {
            bundle: "web.assets_web",
            isCurrent: this.store.isOdooWhiteTheme,
            label: _t("Light theme"),
            name: "light",
        },
        {
            bundle: "web.assets_web_dark",
            isCurrent: !this.store.isOdooWhiteTheme,
            label: _t("Dark theme"),
            name: "dark",
        },
    ];

    setup() {
        // only exists in the browser, for the time of the preview
        this.message = this.store["mail.message"].insert({
            id: this.store.getNextTemporaryId(),
            author_id: this.store.self_user.partner_id,
            body: _t("Hello!"),
            date: DateTime.now(),
            message_type: "comment",
        });
        onWillDestroy(() => this.message.delete());
    }
}
