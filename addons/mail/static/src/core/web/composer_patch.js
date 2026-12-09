import { TranslatePlugin } from "@html_editor/main/translate/translate_plugin";
import { SIGNATURE_CLASS } from "@html_editor/main/user_signature_plugin";
import { childNodes } from "@html_editor/utils/dom_traversal";

import { Composer } from "@mail/core/common/composer";
import { MentionClickPlugin } from "@mail/core/web/mention_click_plugin";
import { useMentionPreview } from "@mail/core/web/mention_preview";
import { createElementFromContent, getInnerHtml } from "@mail/utils/common/html";

import { patch } from "@web/core/utils/patch";
import { renderToElement } from "@web/core/utils/render";

patch(Composer.prototype, {
    setup() {
        super.setup(...arguments);
        this.mentionPreview = useMentionPreview();
    },
    /**
     * Construct an editor friendly html representation of the body.
     *
     * @param {string|ReturnType<markup>} defaultBody
     * @param {string|ReturnType<markup>} [signature=""]
     * @returns {ReturnType<markup>}
     */
    formatDefaultBodyForFullComposer(defaultBody, signature = "") {
        const fragment = createElementFromContent(defaultBody);
        if (!fragment.firstChild) {
            fragment.append(document.createElement("BR"));
        }
        if (signature) {
            const signatureEl = renderToElement("html_editor.Signature", {
                signature,
                signatureClass: SIGNATURE_CLASS,
            });
            fragment.append(document.createElement("BR"));
            fragment.append(signatureEl);
        }
        const container = document.createElement("DIV");
        container.append(...childNodes(fragment));
        return getInnerHtml(container);
    },
    get wysiwygConfig() {
        const config = super.wysiwygConfig;
        const Plugins = [...config.Plugins, MentionClickPlugin];
        if (this.composerService.htmlEnabled) {
            Plugins.push(TranslatePlugin);
        }
        return {
            ...config,
            composerPluginDependencies: {
                ...config.composerPluginDependencies,
                onClickMention: (ev) => this.mentionPreview.handleClick(ev),
            },
            Plugins,
        };
    },
});
