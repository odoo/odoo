import { loadIframe, loadIframeBundles } from "@mail/convert_inline/iframe_utils";
import { RoleColorPreviewMessage } from "@mail/views/web/fields/role_color_badge/role_color_preview_message";

import { Component, onMounted, signal, types as t, useProps, useScope } from "@odoo/owl";

import { localization } from "@web/core/l10n/localization";
import { useRootCreator } from "@web/core/utils/hooks";

/**
 * Shows a message in the theme of the given bundle, for a theme other than the
 * one of the page: a page only has the styles of its own theme, hence the iframe.
 */
export class RoleColorPreviewIframe extends Component {
    static template = "mail.RoleColorPreviewIframe";

    props = useProps({
        bundle: t.string(),
        hexCode: t.signal(t.string()),
        message: t.object(),
    });

    createRoot = useRootCreator();
    iframeRef = signal.ref();
    isReady = signal(false);
    scope = useScope();

    setup() {
        onMounted(() => this.mountMessage());
    }

    async mountMessage() {
        const { bundle, hexCode, message } = this.props;
        await loadIframe(this.iframeRef(), async (iframe) => {
            const { body } = iframe.contentDocument;
            // same background as the message list of Discuss
            body.className = "o-mail-DiscussContent px-1 py-2";
            body.style.backgroundColor = "var(--o-view-background-color)";
            body.style.direction = localization.direction;
            const root = this.createRoot(RoleColorPreviewMessage, {
                props: { hasActions: false, hexCode, message },
            });
            await Promise.all([
                loadIframeBundles(iframe, [bundle], { css: true }),
                root.mount(body),
            ]);
        });
        if (!this.scope.isDestroyed()) {
            this.isReady.set(true);
        }
    }
}
