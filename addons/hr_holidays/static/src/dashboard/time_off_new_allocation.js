import { Component, t, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useNewAllocationRequest } from "../views/hooks";

export class TimeOffNewAllocation extends Component {
    static template = "hr_holidays.TimeOffNewAllocation";

    props = useProps({
        employeeId: t.number(),
    });

    setup() {
        this.newAllocRequest = useNewAllocationRequest();
    }

    openNewAllocation() {
        this.newAllocRequest({ employeeId: this.props.employeeId });
    }
}

registry.category("view_widgets").add("time_off_new_allocation", {
    component: TimeOffNewAllocation,
    extractProps: (widgetInfo, dynamicInfo, { employee_id }) => ({ employeeId: employee_id }),
});
