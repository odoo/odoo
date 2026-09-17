import { ExpenseDashboard } from "@hr_expense/components/expense_dashboard";
import { ExpenseDocumentDropZone } from "@hr_expense/mixins/document_upload";
import { ExpenseCollectionAction } from "@hr_expense/mixins/expense_collection_action";

import { registry } from '@web/core/registry';
import { listView } from "@web/views/list/list_view";

import { ListController } from "@web/views/list/list_controller";
import { ListRenderer, listRendererProps } from "@web/views/list/list_renderer";

export class ExpenseListController extends ExpenseCollectionAction(ListController) {
    static template = `hr_expense.ListView`;

    get actionMenuItems() {
        // Remove automatic print in order to replace it
        const menuItems = super.actionMenuItems || {};
        if (menuItems.print) {
            menuItems.print = [];
        }
        return menuItems;
    }

    async onClickPrintSelected() {
        const recordIds = this.model.root.selection.map((r) => r.resId);
        this.env.services.action.doAction('hr_expense.action_report_hr_expense', {
            additionalContext: { active_ids: recordIds },
        });
    }

    _hookEndOnWillStart() {
        // Extends ExpenseCollectionAction
        super._hookEndOnWillStart()
        if (!this.userHasEmployee && !this.userIsExpenseTeamApprover) {
            this.activeActions.create = false;
        }
    }
}

export class ExpenseListRenderer extends ExpenseDocumentDropZone(ListRenderer, listRendererProps) {
    static template = "hr_expense.ListRenderer";
}

export class ExpenseDashboardListRenderer extends ExpenseListRenderer {
    static components = { ...ExpenseDashboardListRenderer.components, ExpenseDashboard };
    static template = "hr_expense.DashboardListRenderer";
}

registry.category('views').add('hr_expense_tree', {
    ...listView,
    buttonTemplate: 'hr_expense.ListButtons',
    Controller: ExpenseListController,
    Renderer: ExpenseListRenderer,
});

registry.category('views').add('hr_expense_dashboard_tree', {
    ...listView,
    buttonTemplate: 'hr_expense.ListButtons',
    Controller: ExpenseListController,
    Renderer: ExpenseDashboardListRenderer,
});
