import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";

function confirmCancel(action) {
    const dialog = useService("dialog");
    const orm = useService("orm");
    const actionService = useService("action");
    dialog.add(ConfirmationDialog, {
        body: _t("Are you sure you want to cancel the selected transfers?"),
        confirmLabel: _t("OK"),
        confirm: async () => {
            await orm.call("stock.picking", "action_cancel", [action.params.picking_ids]);
            await actionService.doAction("soft_reload");
            if (action.params.done_picking_ids.length) {
                await orm.call("stock.picking", "action_cancel", [action.params.done_picking_ids]);
            }
        },
        cancel: () => {},
    });
}

registry.category("actions").add("stock.confirm_cancel", confirmCancel);
