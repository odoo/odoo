import { SaleFileUploadKanbanController } from '@sale/views/kanban/sale_file_upload_kanban/kanban_controller';
import { SaleTemplateDropdown } from '@sale_management/views/components/template_dropdown';
import { patch } from '@web/core/utils/patch';

patch(SaleFileUploadKanbanController, {
    components: {
        ...SaleFileUploadKanbanController.components,
        SaleTemplateDropdown,
    },
});
