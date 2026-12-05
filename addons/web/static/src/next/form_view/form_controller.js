import { Component, t, useProps } from "@odoo/owl";
import { SIZES } from "@web/core/ui/ui_utils";
import { useBus, useService } from "@web/core/utils/hooks";
import { render } from "@web/owl2/utils";
import { Layout } from "@web/search/layout";
import { standardViewProps } from "@web/views/standard_view_props";
import { useRelModel } from "../rel_model/rel_model";

export class FormController extends Component {
    static template = "web.next.FormController";
    static components = { Layout };

    props = useProps({
        ...standardViewProps,
        Model: t.function(),
        Renderer: t.function(),
        /** @type {any} see `FormArchInfo` */
        archInfo: t.object(),
    });

    model = useRelModel(this.props.Model, {
        resModel: this.props.resModel,
        specification: this.props.archInfo.specification,
        relatedModels: this.props.relatedModels,
        isMonoRecord: true,
        resId: this.props.resId || false,
    });

    ui = useService("ui");

    setup() {
        useBus(this.ui.bus, "resize", () => render(this));
    }

    className() {
        const { size } = this.ui;
        return {
            ...(this.props.className && { [this.props.className]: true }),
            o_xxs_form_view: size <= SIZES.XS,
            "o_xxl_form_view h-100": size === SIZES.XXL,
        };
    }
}
