import { Component, signal, t, usePlugin, useProps } from "@odoo/owl";
import { evaluateBooleanExpr } from "@web/core/py_js/py";
import { UIPlugin } from "@web/core/ui/ui_plugin";
import { getBasicEvalContext } from "@web/model/relational_model/utils";
import { BannerCompiler } from "@web/views/banner/banner_compiler";
import { ViewButton } from "@web/views/view_button/view_button";
import { useViewButtons } from "@web/views/view_button/view_button_hook";
import { useViewCompiler } from "@web/views/view_compiler";
import { Widget } from "@web/views/widgets/widget";

export class BannerRenderer extends Component {
    static template = "web.BannerRenderer";
    static components = { ViewButton, Widget };
    props = useProps({
        archInfo: t.object(),
        bannerModel: t.object(),
    });

    rootRef = signal.ref();

    setup() {
        this.ui = usePlugin(UIPlugin);
        const templates = useViewCompiler(
            BannerCompiler,
            { banner: this.props.archInfo.xmlDoc },
            { recordExpr: "__comp__.bannerRecord" }
        );
        this.bannerTemplate = templates.banner;
        this.evaluateBooleanExpr = evaluateBooleanExpr;

        useViewButtons(this.rootRef, { reload: () => this.reload() });
    }

    /**
     * Fake "record" given to the ViewButtons of the banner, and used to
     * evaluate `invisible` attributes: there is no record, only the action
     * context and the data of the banner.
     */
    get bannerRecord() {
        const context = this.env.searchModel.context;
        const evalContext = {
            ...getBasicEvalContext({ context }),
            data: this.props.bannerModel.data,
        };
        return {
            context,
            evalContext,
            evalContextWithVirtualIds: evalContext,
            resIds: [],
            resModel: this.env.searchModel.resModel,
        };
    }

    get renderingContext() {
        return {
            data: this.props.bannerModel.data,
            __comp__: Object.assign(Object.create(this), { this: this }),
        };
    }

    reload() {
        return this.env.searchModel.search();
    }
}
