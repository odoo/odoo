import { registry } from "@web/core/registry";
import { saleFileUploadKanbanView } from "../sale_file_upload_kanban/sale_file_upload_kanban_view";

registry.category("views").add("sale_dashboard_kanban", saleFileUploadKanbanView);
