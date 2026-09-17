import { patch } from "@web/core/utils/patch";
import { ExpenseListController } from "@hr_expense/views/list";
import { ExpenseKanbanController } from "@hr_expense/views/kanban";

const actionAdditionalContextPatch = () => ({
    _actionAdditionalContext(action) {
        // Add accounting-related keys in context
        const context = { ...super._actionAdditionalContext(action), dont_redirect_to_payments: 1 };
        if (action === 'action_approve') {
            context['validate_analytic'] = true;
        }
        return context;
    },
});

patch(ExpenseListController.prototype, actionAdditionalContextPatch());
patch(ExpenseKanbanController.prototype, actionAdditionalContextPatch());
