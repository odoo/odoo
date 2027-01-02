import { patch } from "@web/core/utils/patch";
import { ActionableErrors } from "@account/components/actionable_errors/actionable_errors";

patch(ActionableErrors.prototype, {
    async dismiss(errorData) {
        const [model, method, args] = errorData.dismiss_call;
        await this.orm.call(model, method, args);
        this.env.model.action.doAction("soft_reload");
    },
});
