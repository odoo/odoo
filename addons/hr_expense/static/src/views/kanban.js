import { registry } from '@web/core/registry';

import { ExpenseDocumentDropZone, useExpenseDocumentUploadInput } from "@hr_expense/document_upload/document_upload";
import { ExpenseCollectionAction } from "@hr_expense/mixins/expense_collection_action";

import { kanbanView } from '@web/views/kanban/kanban_view';
import { KanbanController } from '@web/views/kanban/kanban_controller';
import { KanbanRenderer, kanbanRendererProps } from '@web/views/kanban/kanban_renderer';

export class ExpenseKanbanController extends ExpenseCollectionAction(KanbanController) {
    static template = "hr_expense.KanbanView";

    setup() {
        super.setup();
        this.expenseUpload = useExpenseDocumentUploadInput({
            viewType: () => this.env.config.viewType,
            context: () => this.props.context,
        });
    }

    get canCreate() {
        // Extends KanbanController
        if (!this.userHasEmployee && !this.userIsExpenseTeamApprover) {
            return false;
        }
        return super.canCreate;
    }
}

export class ExpenseKanbanRenderer extends ExpenseDocumentDropZone(KanbanRenderer, kanbanRendererProps) {
    static template = "hr_expense.KanbanRenderer";
}

registry.category('views').add('hr_expense_kanban', {
    ...kanbanView,
    Controller: ExpenseKanbanController,
    Renderer: ExpenseKanbanRenderer,
    buttonTemplate: "hr_expense.KanbanView.Buttons"
});
