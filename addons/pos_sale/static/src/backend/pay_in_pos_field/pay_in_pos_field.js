import { Component, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { standardFieldProps } from "@web/views/fields/standard_field_props";
import { useViewButtonHandler } from "@web/views/view_button/view_button_hook";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";

export class PayInPosField extends Component {
    static template = "pos_sale.PayInPosField";
    static components = { Dropdown, DropdownItem };
    props = useProps(standardFieldProps);

    handleViewButton = useViewButtonHandler();

    openPos(session) {
        this.handleViewButton({
            clickParams: {
                type: "object",
                name: "action_pay_in_pos",
                args: JSON.stringify([session.id]),
            },
            getResParams: () => this.props.record,
        });
    }
}

registry.category("fields").add("pay_in_pos", {
    component: PayInPosField,
    supportedTypes: ["json"],
});
