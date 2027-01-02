import { registry } from "@web/core/registry";
import { _t } from "@web/core/l10n/translation";
import { Component, t, useProps } from "@odoo/owl";

export class LeadDaysWidget extends Component {
    static template = "stock.leadDaysWidget";

    props = useProps({
        name: t.string().optional(),
        record: t.object().optional(),
        leadDaysDescription: t.array().optional(),
        leadDaysHeader: t.object().optional(),
    });

    setup() {
        const leadDays = this.props.record && JSON.parse(this.props.record.data[this.props.name]);
        this.leadDaysHeader = this.props.leadDaysHeader || leadDays?.lead_days_header;
        this.leadDaysDescription =
            this.props.leadDaysDescription || leadDays?.lead_days_description;
    }
}

export const leadDaysWidget = {
    component: LeadDaysWidget,
    displayName: _t("Lead Days Widget"),
    supportedTypes: ["char"],
};
registry.category("fields").add("lead_days_widget", leadDaysWidget);
