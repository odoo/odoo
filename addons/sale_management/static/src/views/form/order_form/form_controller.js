import { FormController } from "@web/views/form/form_controller";
import { SaleTemplateDropdown } from "@sale_management/components/template_dropdown/template_dropdown";
import { patch } from "@web/core/utils/patch";

patch(FormController, {
    components: {
        ...FormController.components,
        SaleTemplateDropdown,
    },
});
