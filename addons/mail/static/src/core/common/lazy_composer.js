import { Component, onWillStart, useProps, xml } from "@odoo/owl";
import { loadBundle } from "@web/core/assets";
import { registry } from "@web/core/registry";

const composerBundles = registry.category("mail.lazy_composer_bundles");

export class LazyComposer extends Component {
    static template = xml`<t t-component="this.Composer" t-props="this.props"/>`;
    props = useProps();

    setup() {
        const components = registry.category("lazy_components");
        this.Composer = components.get("mail.Composer", null);
        const bundles = composerBundles.getAll();
        if (!this.Composer || bundles.length) {
            onWillStart(async () => {
                // Load sequentially so each bundle's JS dependencies are already defined.
                await loadBundle("html_editor.assets_editor_frontend");
                if (bundles.length) {
                    await loadBundle("mail.assets_composer_helpers");
                }
                await Promise.all(bundles.map((bundle) => loadBundle(bundle)));
                for (const bundle of bundles) {
                    composerBundles.remove(bundle);
                }
                this.Composer = components.get("mail.Composer");
            });
        }
    }
}
