import { Component, onWillStart, useProps, xml } from "@odoo/owl";
import { loadBundle } from "@web/core/assets";
import { registry } from "@web/core/registry";

const composerBundles = registry.category("mail.lazy_composer_bundles");

/**
 * Renders the composer, loading it with the editor first if it is not there yet.
 * Bundles that only show the messages (portal chatter, livechat) register the
 * bundle of their composer in `mail.lazy_composer_bundles`: it is removed from
 * the registry once loaded.
 */
export class LazyComposer extends Component {
    static template = xml`<t t-component="this.Composer" t-props="this.props"/>`;
    props = useProps();

    setup() {
        const components = registry.category("lazy_components");
        this.Composer = components.get("mail.Composer", null);
        const bundles = composerBundles.getAll();
        if (!this.Composer || bundles.length) {
            onWillStart(async () => {
                // The editor first, or the composer is reported as missing dependencies.
                await loadBundle("html_editor.assets_editor_frontend");
                await Promise.all(bundles.map((bundle) => loadBundle(bundle)));
                for (const bundle of bundles) {
                    composerBundles.remove(bundle);
                }
                this.Composer = components.get("mail.Composer");
            });
        }
    }
}
