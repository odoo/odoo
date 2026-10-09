import { patch } from '@web/core/utils/patch';
import { saleListView } from '@sale/views/list/sale_onboarding_list/list_view';

patch(saleListView, {
    buttonTemplate: 'sale_management.SaleManagementTemplateListView.Buttons',
});
