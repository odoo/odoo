import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { ColorField, colorField } from "@web/views/fields/color/color_field";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";
import { Component, useProps } from "@odoo/owl";

export class LivechatColorField extends ColorField {
    get color() {
        return super.color || this.props.record.data[`default_${this.props.name}`];
    }
}

registry.category("fields").add("livechat_color", {
    ...colorField,
    component: LivechatColorField,
    fieldDependencies: ({ name }) => [{ name: `default_${name}`, type: "char" }],
});

/** Icon and texts of each colors source, by `default_colors_source` value. */
export const livechatColorsSourceRegistry = registry.category("im_livechat.colors_source");

livechatColorsSourceRegistry.add("default", {
    icon: "palette",
    status: _t("Using the default colors"),
    reset: _t("Reset to the default colors"),
});

export class LivechatColorsSource extends Component {
    static template = "im_livechat.LivechatColorsSource";
    props = useProps({ ...standardWidgetProps });

    get isCustom() {
        return Boolean(
            this.props.record.data.primary_color || this.props.record.data.secondary_color
        );
    }

    get colorsSource() {
        return livechatColorsSourceRegistry.get(this.props.record.data.default_colors_source);
    }

    onReset() {
        this.props.record.update({ primary_color: false, secondary_color: false });
    }
}

registry.category("view_widgets").add("livechat_colors_source", {
    component: LivechatColorsSource,
    fieldDependencies: [{ name: "default_colors_source", type: "selection" }],
});
