import { Component, computed, t, useProps } from "@odoo/owl";

export class BannerWidget extends Component {
    static template = "web.BannerWidget";
    props = useProps({
        widgetInfo: t.object(),
        dynamicProps: t.object().optional(),
    });

    widget = computed(() => this.props.widgetInfo.widget);

    widgetProps = computed(() => {
        const { widgetInfo } = this.props;
        const { extractProps } = this.widget();
        return {
            readonly: true,
            ...extractProps?.(widgetInfo, { readonly: true }),
            ...this.props.dynamicProps,
        };
    });
}
