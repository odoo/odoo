import { Component, useProps, t } from "@odoo/owl";

export class PreviewBanner extends Component {
    static template = "website.PreviewBanner";
    props = useProps({
        message: t.string(),
        slots: t.object().optional(),
    });
}
