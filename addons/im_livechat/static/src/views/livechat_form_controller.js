import { StorePlugin } from "@mail/core/common/store_plugin";
import { usePlugin } from "@odoo/owl";
import { FormController } from "@web/views/form/form_controller";

export class LivechatSessionFormController extends FormController {
    setup() {
        super.setup();
        this.store = usePlugin(StorePlugin);
    }
    get channel() {
        return this.store["discuss.channel"].get(this.model.root.resId);
    }
    displayName() {
        return this.channel?.displayName || super.displayName();
    }
}
