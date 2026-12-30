import { useNewAllocationRequest } from "@hr_holidays/views/hooks";
import { Component, onWillStart, proxy, types as t, usePlugin, useProps } from "@odoo/owl";
import { DateTimeInput } from "@web/core/datetime/datetime_input";
import { useService } from "@web/core/utils/hooks";
import { _t } from "@web/core/l10n/translation";
import { user } from "@web/core/user";
import { TimeOffPlugin } from "../views/time_off_plugin";
import { TimeOffCard } from "./time_off_card";

export class TimeOffDashboard extends Component {
    static components = { TimeOffCard, DateTimeInput };
    static template = "hr_holidays.TimeOffDashboard";

    props = useProps({
        employeeId: t.or([t.number(), t.literal(null)]),
    });

    setup() {
        this.orm = useService("orm");
        this.actionService = useService("action");
        this.newAllocRequest = useNewAllocationRequest();
        this.state = proxy({
            date: luxon.DateTime.now(),
            today: luxon.DateTime.now(),
            holidays: [],
            allocationsNumber: "",
        });

        usePlugin(TimeOffPlugin).onUpdateDashboard(() => this.loadDashboardData());

        onWillStart(async () => {
            const [canAllocate] = await Promise.all([
                this.props.employeeId && user.hasGroup("hr_holidays.group_hr_holidays_user"),
                this.loadDashboardData(),
            ]);
            this.canAllocate = canAllocate;
        });
    }

    getContext() {
        const context = { from_dashboard: true };
        if (this.props && this.props.employeeId !== null) {
            context["employee_id"] = this.props.employeeId;
        }
        return context;
    }

    async loadDashboardData(date = false) {
        const context = this.getContext();
        if (date) {
            this.state.date = date;
        }
        const dashboardData = await this.orm.call(
            "hr.employee",
            "get_time_off_dashboard_data",
            [this.state.date],
            { context }
        );
        this.state.holidays = dashboardData["allocation_data"];
        this.state.allocationsNumber = dashboardData["allocations_number"];
    }

    openNewAllocation() {
        this.newAllocRequest({ employeeId: this.props.employeeId });
    }

    openPendingAllocations() {
        const context = this.getContext();
        this.actionService.doAction({
            type: "ir.actions.act_window",
            name: _t("Pending Allocations"),
            res_model: "hr.leave.allocation",
            views: [
                [false, "list"],
                [false, "form"],
            ],
            domain: [["state", "in", ["confirm", "validate1"]]],
            context,
        });
    }
}
