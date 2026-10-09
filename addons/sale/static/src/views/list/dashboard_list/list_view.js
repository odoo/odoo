import { registry } from '@web/core/registry';
import { SaleFileUploadListRenderer } from '../sale_file_upload_list/list_renderer';
import { saleFileUploadListView } from '../sale_file_upload_list/list_view';
import { SaleFileUploadListController } from '../sale_file_upload_list/list_controller';
import { Dashboard } from '@sale/components/dashboard/dashboard';

export class DashboardListRenderer extends SaleFileUploadListRenderer {
    static template = 'sale.ListRenderer';
    static components = {
        ...SaleFileUploadListRenderer.components,
        Dashboard,
    };
}

export class DashboardListController extends SaleFileUploadListController {
    get actionMenuProps() {
        const actionMenuProps = super.actionMenuProps;
        return {
            ...actionMenuProps,
            onActionExecuted: ({ noReload } = {}) => {
                actionMenuProps.onActionExecuted({ noReload });
                if (!noReload) {
                    this.env.bus.trigger("reload");
                }
            },
        };
    }
}

export const dashboardListView = Object.assign(Object.create(saleFileUploadListView), {
    Controller: DashboardListController,
    Renderer: DashboardListRenderer,
});

registry.category('views').add('sale_dashboard_list', dashboardListView);
