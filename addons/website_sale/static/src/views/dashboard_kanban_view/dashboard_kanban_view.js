import { registry } from "@web/core/registry";
import { saleKanbanView } from "@sale/views/sale_onboarding_kanban/sale_onboarding_kanban_view";

registry.category("views").add("website_sale_dashboard_kanban", saleKanbanView);
