import { registry } from "@web/core/registry";
import { _t } from "@web/core/l10n/translation";
import { Component, t, useProps, usePlugin } from "@odoo/owl";
import { standardFieldProps } from "@web/views/fields/standard_field_props";
import { ORM } from "@web/core/orm_plugin";

// --------------------------------------------------------------------------
// Lead Days
// --------------------------------------------------------------------------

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

// --------------------------------------------------------------------------
// Update Button
// --------------------------------------------------------------------------

export class UpdateButton extends Component {
    static template = "stock.updateButton";

    props = useProps(standardFieldProps);

    setup() {
        super.setup();
        this.orm = usePlugin(ORM);
    }

    async updateDailyDemand(ev) {
        if (this.props.record.data.based_on != "custom") {
            const daily = await this.orm.call("stock.replenishment.info", "get_daily_demand", [
                this.props.record.resId,
                this.props.record.data.based_on,
                this.props.record.data.percent_factor,
            ]);
            this.props.record.update({
                daily_demand: daily,
            });
            this.props.record.update({
                based_on: this.props.record.data.based_on,
            });
        }
    }
}

export const updateButton = {
    component: UpdateButton,
};
registry.category("fields").add("update_demand_button", updateButton);
