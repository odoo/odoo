import { FormController } from "@web/views/form/form_controller";
import { registry } from "@web/core/registry";
import { formView } from "@web/views/form/form_view";
import { usePlugin } from "@odoo/owl";
import { ActionPlugin } from "@web/webclient/actions/action_plugin";
import { ORM } from "@web/core/orm_plugin";

class PickingFormController extends FormController {
    setup() {
        super.setup();
        this.actionPlugin = usePlugin(ActionPlugin);
        this.orm = usePlugin(ORM);
    }

    async onWillSaveRecord(record, changes) {

        const picking = this.model.root.data;
        if (["draft", "cancel"].includes(picking.state) || !changes.move_ids) {
            return super.onWillSaveRecord(record, changes);
        }

        const toRemoveMoveIds = [];
        const otherMoveCommands = [];
        for (const command of changes.move_ids) {
            if (command[0] === 2) {
                toRemoveMoveIds.push(command[1]);
            } else {
                otherMoveCommands.push(command);
            }
        }

        if (!toRemoveMoveIds.length) {
            return super.onWillSaveRecord(record, changes);
        }
        if (otherMoveCommands.length){
            changes.move_ids = otherMoveCommands;
        } else {
            delete changes.move_ids;
        }

        const action = await this.orm.call("stock.move", "action_remove_demand", [toRemoveMoveIds]);
        if (action && typeof action === "object") {
            await new Promise((resolve) => {
                this.actionPlugin.doAction(action, { onClose: resolve });
            });
        }
        return super.onWillSaveRecord(record, changes);
    }
}

registry.category("views").add("picking_from_controller", {
    ...formView,
    Controller: PickingFormController,
});
