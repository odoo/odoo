import { Component, signal, t, usePlugin, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { UIPlugin } from "@web/core/ui/ui_plugin";
import { BannerRenderer } from "@web/views/banner/banner_renderer";

export class Banner extends Component {
    static template = "web.Banner";
    static components = { BannerRenderer };
    props = useProps({
        archInfo: t.object(),
    });

    setup() {
        this.ui = usePlugin(UIPlugin);
        this.isFolded = signal(true);
    }

    get title() {
        return this.props.archInfo.title || _t("Insights");
    }
}
