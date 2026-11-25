import { canRequestAllocation } from "@hr_holidays/utils";
import { onWillStart } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { FormController } from "@web/views/form/form_controller";
import { formView } from "@web/views/form/form_view";

export class AllocationFormController extends FormController {
    setup() {
        super.setup();
        onWillStart(async () => {
            if (this.canCreate) {
                this.canCreate = await canRequestAllocation(this.orm);
            }
        });
    }
}

registry.category("views").add("hr_leave_allocation_form", {
    ...formView,
    Controller: AllocationFormController,
});
