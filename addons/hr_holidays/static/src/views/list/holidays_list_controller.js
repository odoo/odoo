import { canRequestAllocation, userHasEmployeeInCurrentCompany } from "@hr_holidays/utils";
import { exportTimeOffRecords } from "@hr_holidays/views/hr_leave_export";
import { HrHolidaysSearchModel } from "@hr_holidays/search/hr_holidays_search_model";
import { onWillStart } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useBus, useService } from "@web/core/utils/hooks";
import { ListController } from "@web/views/list/list_controller";
import { listView } from "@web/views/list/list_view";
import {
    provideViewButtonHandler,
    useViewButtonHandler,
} from "@web/views/view_button/view_button_hook";

export class HolidaysListController extends ListController {
    static template = "hr_holidays.HolidaysListView";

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

        // Store reference to original button click handler for fallback
        this.onClickViewButton = useViewButtonHandler();
        provideViewButtonHandler(this.handleViewButtonClick.bind(this));

        onWillStart(async () => {
            const ignoreActions = [
                "hr_holidays.hr_leave_action_action_approve_department",
                "hr_holidays.hr_leave_allocation_action_approve_department",
            ];
            const ignoreHasEmployee = ignoreActions.includes(this.env.config.actionXmlId);
            const [hasEmployee, canRequest] = await Promise.all([
                userHasEmployeeInCurrentCompany(this.orm),
                this.props.resModel === "hr.leave.allocation" && this.activeActions.create
                    ? canRequestAllocation(this.orm)
                    : true,
            ]);
            if (!canRequest) {
                this.activeActions = { ...this.activeActions, create: false, duplicate: false };
            }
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

    /**
     * Returns permission filters for holiday/leave actions.
     * Each filter checks if a record has the required permissions for the specific action.
     */
    get actionFilters() {
        return {
            action_approve: (record) => record.data.can_approve || record.data.can_validate,
            action_refuse: (record) => record.data.can_refuse,
        };
    }

    /**
     * Intercepts button clicks to apply permission-based filtering for holiday actions.
     * For approve/refuse actions, only processes records that have the required permissions.
     * Falls back to original handler if no eligible records or for other actions.
     *
     * @param {Object} params - Button click parameters containing action details
     */
    handleViewButtonClick(params) {
        const actionName = params.clickParams.name;
        const filter = this.actionFilters[actionName];
        if (filter) {
            const eligibleRecords = this.model.root.selection.filter(filter);
            if (actionName === "action_adjust_corresponding_payslip") {
                return this.onClickViewButton(params);
            }
            else if (eligibleRecords.length) {
                this.executeAction(actionName, eligibleRecords);
            } else {
                this.onClickViewButton(params);
            }
        } else {
            this.onClickViewButton(params);
        }
    }

    /**
     * Determines whether a button should be displayed based on current selection and permissions.
     * Only shows approve/refuse buttons if at least one selected record has the required permissions.
     *
     * @param {Object} button - Button configuration object
     * @returns {boolean} True if button should be displayed
     */
    displayButton(button) {
        const { selection } = this.model.root;
        if (!selection.length) {
            return false;
        }
        const filter = this.actionFilters[button.clickParams.name];
        return filter ? selection.some(filter) : false;
    }

    /**
     * Executes an action (approve/refuse) on the specified records and refreshes the view.
     *
     * @param {string} functionName - Name of the backend method to call
     * @param {Array} records - Array of record objects to process
     */
    async executeAction(functionName, records) {
        await this.orm.call(this.props.resModel, functionName, [
            records.map((record) => record.resId),
        ]);
        await this.actionService.doAction({
            type: "ir.actions.client",
            tag: "soft_reload",
        });
    }
}

export const holidaysListView = {
    ...listView,
    Controller: HolidaysListController,
    SearchModel: HrHolidaysSearchModel,
};

registry.category("views").add("hr_holidays_payslip_list", holidaysListView);
