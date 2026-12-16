
declare module "services" {
    import { customerDisplayService } from "@point_of_sale/customer_display/customer_display_service";
    import { alertService } from "@point_of_sale/app/services/alert_service";
    import { posService } from "@point_of_sale/app/services/pos_store";
    import { reportService } from "@point_of_sale/app/services/report_service";

    export interface Services {
        alert: typeof alertService;
        customer_display_service: typeof customerDisplayService;
        pos: typeof posService;
        report: typeof reportService;
    }
}
