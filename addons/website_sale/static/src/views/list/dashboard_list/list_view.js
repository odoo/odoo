import { registry } from '@web/core/registry';
import { ListRenderer } from '@web/views/list/list_renderer';
import { DashboardListController } from '@sale/views/list/dashboard_list/list_view';
import { saleListView } from '@sale/views/list/sale_onboarding_list/list_view';
import { WebsiteSaleDashboard } from '@website_sale/components/dashboard/dashboard';

export class DashboardListRenderer extends ListRenderer {
    static template = 'website_sale.ListRenderer';
    static components = {
        ...ListRenderer.components,
        WebsiteSaleDashboard,
    };
}

export class eCommerceDashboardListController extends DashboardListController {
    async afterExecuteActionButton(clickParams) {
        await super.afterExecuteActionButton(clickParams);
        this.env.bus.trigger("reload");
    }
}

export const dashboardListView = {
    ...saleListView,
    Renderer: DashboardListRenderer,
    Controller: eCommerceDashboardListController,
};

registry.category('views').add('website_sale_dashboard_list', dashboardListView);
