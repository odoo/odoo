import { patch } from '@web/core/utils/patch';
import { saleKanbanView } from '@sale/views/kanban/sale_onboarding_kanban/kanban_view';

patch(saleKanbanView, {
    buttonTemplate: 'sale_management.SaleManagementTemplateKanbanView.Buttons',
});
