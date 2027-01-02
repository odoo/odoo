import { userHasEmployeeInCurrentCompany } from "@hr_holidays/utils";
import { exportTimeOffRecords } from "@hr_holidays/views/hr_leave_export";
import { HrHolidaysSearchModel } from "@hr_holidays/search/hr_holidays_search_model";
import { onWillStart } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useBus, useService } from "@web/core/utils/hooks";
import { ListController } from "@web/views/list/list_controller";
import { listView } from "@web/views/list/list_view";

export class HolidaysListController extends ListController {
    setup() {
        // Registered before super.setup() so that it runs before (and stops) the
        // generic "Export All" listener installed by the list controller.
        // The controller is shared with the allocation list: keep the generic export there.
        if (this.props.resModel === "hr.leave") {
            useBus(this.env.searchModel, "direct-export-data", (ev) => {
                ev.stopImmediatePropagation();
                exportTimeOffRecords({
                    resModel: this.model.root.resModel,
                    domain: this.model.root.domain,
                    context: this.model.root.context,
                });
            });
        }
        super.setup();
        this.orm = useService("orm");

        onWillStart(async () => {
            const hasEmployee = await userHasEmployeeInCurrentCompany(this.orm);
            const ignoreActions = [
                "hr_holidays.hr_leave_action_action_approve_department",
                "hr_holidays.hr_leave_allocation_action_approve_department",
            ];
            const ignoreHasEmployee = ignoreActions.includes(this.env.config.actionXmlId);
            if (!hasEmployee && !ignoreHasEmployee) {
                this.env.services.notification.add(
                    _t(
                        "You are not linked to an employee in the current company, so you cannot create requests for yourself."
                    ),
                    { type: "warning" }
                );
            }
        });
    }
}

export const holidaysListView = {
    ...listView,
    Controller: HolidaysListController,
    SearchModel: HrHolidaysSearchModel,
};

registry.category("views").add("hr_holidays_payslip_list", holidaysListView);
