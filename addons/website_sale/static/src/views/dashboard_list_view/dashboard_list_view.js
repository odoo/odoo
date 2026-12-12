import { registry } from "@web/core/registry";
import { saleListView } from "@sale/views/sale_onboarding_list/sale_onboarding_list_view";

registry.category("views").add("website_sale_dashboard_list", saleListView);
