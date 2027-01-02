import { Component, onMounted, onWillStart, signal, t, useProps } from "@odoo/owl";
import { loadBundle } from "@web/core/assets";
import { cookie } from "@web/core/browser/cookie";
import { CopyButton } from "@web/core/copy_button/copy_button";
import { DEFAULT_LANGUAGE_ID, getPreValue, highlightPre } from "./syntax_highlighting_utils";

export class ReadonlySyntaxHighlightingComponent extends Component {
    static template = "html_editor.ReadonlySyntaxHighlighting";
    static components = { CopyButton };

    props = useProps({
        value: t.string(),
        languageId: t.string(),
        host: t.object(),
        showCopyButton: t.boolean().optional(true),
    });

    setup() {
        this.codeRef = signal.ref();
        onWillStart(() =>
            loadBundle(
                `html_editor.assets_prism${cookie.get("color_scheme") === "dark" ? "_dark" : ""}`,
                { targetDoc: this.props.host.ownerDocument }
            )
        );
        onMounted(() => highlightPre(this.codeRef(), this.props.value, this.props.languageId));
    }
}

export const readonlySyntaxHighlightingEmbedding = {
    name: "readonlySyntaxHighlighting",
    Component: ReadonlySyntaxHighlightingComponent,
    getProps: (host) => ({
        host,
        languageId: host.dataset.languageId || DEFAULT_LANGUAGE_ID,
        value: getPreValue(host),
    }),
};
