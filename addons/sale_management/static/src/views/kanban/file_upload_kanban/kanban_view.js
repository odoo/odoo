import { saleFileUploadKanbanView } from '@sale/views/kanban/sale_file_upload_kanban/kanban_view';
import { patch } from '@web/core/utils/patch';

patch(saleFileUploadKanbanView, {
    buttonTemplate: 'sale_management.SaleManagementTemplateKanbanView.Buttons',
});
