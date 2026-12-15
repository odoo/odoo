import { Component, onMounted, signal, usePlugin, useProps, xml } from "@odoo/owl";
import { loadBundle } from "@web/core/assets";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { UIPlugin } from "@web/core/ui/ui_plugin";

const composerBundles = registry.category("mail.lazy_composer_bundles");

export class LazyComposer extends Component {
    // The placeholder has the size of the empty composer of a chatter, for the
    // messages below it not to move once it is loaded.
    static template = xml`
        <t t-if="this.Composer()" t-component="this.Composer()" t-props="this.props"/>
        <div t-elif="this.props.mode === 'extended'" class="o-mail-LazyComposer d-print-none pb-2" t-att-class="{ 'o-isUiSmall': this.ui.isSmall() }" aria-hidden="true">
            <div class="o-mail-LazyComposer-input o-mail-Composer-bg border"/>
            <button class="btn btn-primary btn-sm" disabled="disabled" t-out="this.SEND_TEXT"/>
        </div>`;
    props = useProps();
    ui = usePlugin(UIPlugin);
    SEND_TEXT = _t("Send");

    setup() {
        const components = registry.category("lazy_components");
        this.Composer = signal(components.get("mail.Composer", null));
        const bundles = composerBundles.getAll();
        if (!this.Composer() || bundles.length) {
            this.Composer.set(null);
            // Once mounted, to show the messages without waiting for the composer.
            onMounted(async () => {
                // Load sequentially so each bundle's JS dependencies are already defined.
                await loadBundle("html_editor.assets_editor_frontend");
                if (bundles.length) {
                    await loadBundle("mail.assets_composer_helpers");
                }
                await Promise.all(bundles.map((bundle) => loadBundle(bundle)));
                for (const bundle of bundles) {
                    composerBundles.remove(bundle);
                }
                this.Composer.set(components.get("mail.Composer"));
            });
        }
    }
}
