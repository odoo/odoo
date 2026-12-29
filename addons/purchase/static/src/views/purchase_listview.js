import { registry } from "@web/core/registry";
import { PurchaseFileUploader } from "@purchase/components/purchase_file_uploader/purchase_file_uploader";
import { FileUploadListController } from "@account/views/file_upload_list/file_upload_list_controller";
import { fileUploadListView } from "@account/views/file_upload_list/file_upload_list_view";

export class PurchaseFileUploadListController extends FileUploadListController {
    static template = `purchase.ListView`;
    static components = {
        ...FileUploadListController.components,
        PurchaseFileUploader,
    };
}

export const PurchaseDashBoardListView = {
    ...fileUploadListView,
    Controller: PurchaseFileUploadListController,
};

registry.category("views").add("purchase_dashboard_list", PurchaseDashBoardListView);
