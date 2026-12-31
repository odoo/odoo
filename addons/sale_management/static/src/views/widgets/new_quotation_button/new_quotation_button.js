import { patch } from "@web/core/utils/patch";
import { NewQuotationButton } from "@sale/views/widgets/new_quotation_button/new_quotation_button";
import { CreateChoicesDropdown } from "@web/views/view_components/create_choices_dropdown";

patch(NewQuotationButton, {
    components: {
        ...NewQuotationButton.components,
        CreateChoicesDropdown,
    },
});

patch(NewQuotationButton.prototype, {
    async createQuotation(context) {
        if (!(await this.props.record.save())) {
            return;
        }
        await this.env.services.action.doActionButton({
            resModel: this.props.record.resModel,
            resId: this.props.record.resId,
            name: this.props.action,
            type: "object",
            context: { default_sale_order_template_id: false, ...context },
        });
    },
});
