import { registry } from "@web/core/registry";
import { ListRenderer } from "@web/views/list/list_renderer";
import { X2ManyField, x2ManyField } from "@web/views/fields/x2many/x2many_field";
import { user } from "@web/core/user";
import { useOwnedDialogs } from "@web/core/utils/hooks";
import { onWillStart, usePlugin } from "@odoo/owl";
import { SelectCreateDialog } from "@web/views/view_dialogs/select_create_dialog";
import { _t } from "@web/core/l10n/translation";
import { ORM } from "@web/core/orm_plugin";
import { ActionPlugin } from "@web/webclient/actions/action_plugin";

export class MovesListRenderer extends ListRenderer {
    static createRowTemplate = "stock.AddPackageListRendererRow";

    setup() {
        super.setup();
        this.addDialog = useOwnedDialogs();
        this.orm = usePlugin(ORM);
        this.actionPlugin = usePlugin(ActionPlugin);

        onWillStart(async () => {
            this.hasPackageActive = await user.hasGroup("stock.group_tracking_lot");
        });
    }

    async onClickMovePackage() {
        // If picking doesn't exist yet or location is outdated, it will lead to incorrect results
        const canOpenDialog = await this.forceSave();
        if (!canOpenDialog) {
            return;
        }
        const domain = [];
        if (this.locationId) {
            domain.push(["location_id", "child_of", this.locationId]);
        }
        this.addDialog(SelectCreateDialog, {
            title: _t("Select Packages to Move"),
            noCreate: true,
            multiSelect: true,
            resModel: "stock.package",
            domain,
            context: {
                list_view_ref: "stock.stock_package_view_add_list",
            },
            onSelected: async (resIds) => {
                if (resIds.length) {
                    const done = await this.orm.call("stock.picking", "action_add_entire_packs", [
                        [this.pickingId],
                        resIds,
                    ]);
                    if (done) {
                        await this.actionPlugin.doAction({
                            type: "ir.actions.client",
                            tag: "soft_reload",
                        });
                    }
                }
            },
        });
    }

    get canAddPackage() {
        return (
            this.hasPackageActive &&
            !["done", "cancel"].includes(this.props.list.context.picking_state) &&
            this.props.list.context.picking_type_code !== "incoming"
        );
    }

    async forceSave() {
        // This means the record hasn't been saved once, but we need the picking id to know for which picking we create the move lines.
        const record = this.env.model.root;
        const result = await record.save();
        this.pickingId = record.data.id;
        this.locationId = record.data.location_id?.id;
        return result;
    }

    async onDeleteRecord(record) {
        const picking = record.model.root.data;
        if (!record.resId || ["draft", "cancel"].includes(picking.state)) {
            return super.onDeleteRecord(record);
        }
        if (!(await record.model.root.save())) {
            return;
        }
        const action = await this.orm.call("stock.move", "action_remove_demand", [[record.resId]]);
        if (action && typeof action === "object") {
            await this.actionPlugin.doAction(action, {
                onClose: () => {
                    record.model.root.load();
                },
            });
        } else {
            await record.model.root.load();
        }
    }
}

export class StockMoveX2ManyField extends X2ManyField {
    static components = { ...X2ManyField.components, ListRenderer: MovesListRenderer };
}

export const stockMoveX2ManyField = {
    ...x2ManyField,
    component: StockMoveX2ManyField,
};

registry.category("fields").add("stock_move_one2many", stockMoveX2ManyField);
