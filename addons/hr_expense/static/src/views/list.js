import { ExpenseDocumentDropZone, useExpenseDocumentUploadInput } from "@hr_expense/document_upload/document_upload";
import { ExpenseCollectionAction } from "@hr_expense/mixins/expense_collection_action";

import { registry } from '@web/core/registry';
import { listView } from "@web/views/list/list_view";

import { ListController } from "@web/views/list/list_controller";
import { ListRenderer, listRendererProps } from "@web/views/list/list_renderer";

export class ExpenseListController extends ExpenseCollectionAction(ListController) {
    static template = `hr_expense.ListView`;

    setup() {
        super.setup();
        this.expenseUpload = useExpenseDocumentUploadInput({
            viewType: () => this.env.config.viewType,
            context: () => this.props.context,
        });
    }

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
        this.actionService.doAction('hr_expense.action_report_hr_expense', {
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

registry.category('views').add('hr_expense_tree', {
    ...listView,
    buttonTemplate: 'hr_expense.ListButtons',
    Controller: ExpenseListController,
    Renderer: ExpenseListRenderer,
});

