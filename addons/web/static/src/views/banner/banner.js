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
import { evaluateExpr } from "@web/core/py_js/py";
import { _t } from "@web/core/l10n/translation";
import { UIPlugin } from "@web/core/ui/ui_plugin";
import { useBus } from "@web/core/utils/hooks";
import { BannerRenderer } from "@web/views/banner/banner_renderer";

export class Banner extends Component {
    static template = "web.Banner";
    static components = { BannerRenderer };
    props = useProps({
        archInfo: t.object(),
    });

    setup() {
        this.ui = usePlugin(UIPlugin);
        this.orm = usePlugin(ORM);
        this.isFolded = signal(true);
        this.scope = useScope();
        this.data = signal({});
        this.loadId = 0;
        this.overrides = {};
        const params = (this.params = signal(this.evaluateParams()));
        useSubEnv({
            banner: {
                get params() {
                    return params();
                },
                setParam: (key, value) => {
                    this.overrides[key] = value;
                    return this.loadData();
                },
                reload: () => this.loadData(),
                setData: (data) => this.data.set({ ...this.data(), ...data }),
            },
        });
        const { dataMethod, refresh } = this.props.archInfo;
        if (!dataMethod) {
            return;
        }
        onWillStart(async () => {
            await this.env.model?.whenReady.promise;
            if (!this.scope.isDestroyed()) {
                await this.loadData();
            }
        });
        if (refresh === "search_only") {
            useBus(this.env.searchModel, "update", () => this.loadData());
        } else if (refresh === "search_model" && this.env.model) {
            const { hooks } = this.env.model;
            const onRootLoaded = hooks.onRootLoaded;
            onMounted(() => {
                hooks.onRootLoaded = async (root) => {
                    await onRootLoaded(root);
                    this.loadData(); // do not delay the model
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

    evaluateParams() {
        const { params } = this.props.archInfo;
        return {
            ...(params && evaluateExpr(params, { model: this.env.model })),
            ...this.overrides,
        };
    }

    reload() {
        if (this.props.archInfo.refresh === "none") {
            return this.loadData();
        }
        return this.env.searchModel.search();
    }

    async loadData() {
        const { context, domain, resModel } = this.env.searchModel;
        const loadId = ++this.loadId;
        this.params.set(this.evaluateParams());
        const cache = {
            type: "disk",
            update: "always",
            callback: (result, hasChanged) => {
                if (hasChanged && loadId === this.loadId) {
                    this.data.set(result);
                }
            },
        };
        const { dataMethod } = this.props.archInfo;
        this.data.set(
            await this.orm.cache(cache).call(resModel, dataMethod, [domain], {
                context,
                ...this.params(),
            })
        );
    }
}
