import { registry } from "@web/core/registry";
import { Component, useProps, usePlugin } from "@odoo/owl";
import { standardFieldProps } from "@web/views/fields/standard_field_props";
import { ORM } from "@web/core/orm_plugin";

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
