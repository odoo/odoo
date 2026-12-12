import {
    Component,
    onMounted,
    onWillStart,
    onWillUnmount,
    signal,
    t,
    usePlugin,
    useProps,
    useScope,
} from "@odoo/owl";
import { useSubEnv } from "@web/owl2/utils";
import { ORM } from "@web/core/orm_plugin";
import { _t } from "@web/core/l10n/translation";
import { UIPlugin } from "@web/core/ui/ui_plugin";
import { BannerModel } from "@web/views/banner/banner_model";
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
        this.scope = useScope();
        const { archInfo } = this.props;
        this.banner = new BannerModel(this.env, { archInfo }, { orm: usePlugin(ORM) });
        useSubEnv({ banner: this.banner });
        const { dataMethod, refresh } = archInfo;
        if (!dataMethod) {
            return;
        }
        onWillStart(async () => {
            await this.env.model?.whenReady.promise;
            if (!this.scope.isDestroyed()) {
                await this.banner.load();
            }
        });
        if (refresh && this.env.model) {
            const { hooks } = this.env.model;
            const onRootLoaded = hooks.onRootLoaded;
            onMounted(() => {
                hooks.onRootLoaded = async (root) => {
                    await onRootLoaded(root);
                    this.banner.load(); // do not delay the model
                };
            });
            onWillUnmount(() => {
                hooks.onRootLoaded = onRootLoaded;
            });
        }
    }

    get title() {
        return this.props.archInfo.title || _t("Insights");
    }
}
