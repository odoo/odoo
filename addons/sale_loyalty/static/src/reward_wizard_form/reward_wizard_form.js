import { registry } from "@web/core/registry";
import { formView } from "@web/views/form/form_view";
import { FormController } from "@web/views/form/form_controller";

/**
 * Closing the wizard with the cross does the same as its "Discard" button: it undoes the codes
 * entered in it.
 */
export class RewardWizardFormController extends FormController {
    setup() {
        super.setup();
        if (this.env.dialogData) {
            this.env.dialogData.dismiss = async () => {
                if (await this.model.root.save()) {
                    await this.orm.call(this.props.resModel, "action_cancel", [
                        [this.model.root.resId],
                    ]);
                }
            };
        }
    }
}

registry.category("views").add("sale_loyalty_reward_wizard_form", {
    ...formView,
    Controller: RewardWizardFormController,
});
