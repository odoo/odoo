import { Component, useProps, t } from "@odoo/owl";

export class InfoPopup extends Component {
    static template = "pos_self_order.InfoPopup";
    props = useProps({
        text: t.string(),
        close: t.function(),
        buttons: t.array(t.object({ text: t.string(), onClick: t.function() })),
        subtext: t.string().optional(),
        card: t
            .object({
                title: t.string(),
                subtitle: t.string(),
                aside: t.string(),
            })
            .optional(),
    });
}
