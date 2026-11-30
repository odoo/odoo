import { Component, computed, t, useProps } from "@odoo/owl";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { isRelational } from "@web/model/relational_model/utils";
import { FormViewDialog } from "@web/views/view_dialogs/form_view_dialog";

export class GroupConfigMenu extends Component {
    static template = "web.GroupConfigMenu";
    static components = { Dropdown, DropdownItem };
    props = useProps({
        activeActions: t.object(),
        // entries: [key, descriptor][] — the legacy `{ type: Object }` was
        // never enforced (static props were ignored by the compat layer)
        configItems: t.array(),
        deleteGroup: t.function(),
        dialogClose: t.array(),
        group: t.object(),
        list: t.object(),
    });
    configItems = computed(() => this.getConfigItems());

    setup() {
        this.dialog = useService("dialog");
    }

    getConfigItems() {
        const args = { permissions: this.permissions };
        return this.props.configItems
            .filter(([, desc]) =>
                typeof desc.isVisible === "function" ? desc.isVisible(args) : desc.isVisible
            )
            .map(([key, desc]) => ({
                key,
                label: desc.label,
                class: typeof desc.class === "function" ? desc.class(args) : desc.class,
                icon: desc.icon,
                iconClass: desc.iconClass,
                method:
                    typeof desc.method === "function" ? desc.method : this[desc.method].bind(this),
            }));
    }

    get group() {
        return this.props.group;
    }

    get permissions() {
        return ["canDeleteGroup", "canEditGroup"].reduce((o, key) => {
            Object.defineProperty(o, key, { get: () => this[key]() });
            return o;
        }, {});
    }

    deleteGroup() {
        this.dialog.add(ConfirmationDialog, {
            body: _t("Are you sure you want to delete this column?"),
            confirm: () => this.props.deleteGroup(this.group),
            confirmLabel: _t("Delete"),
            cancel: () => {},
        });
    }

    editGroup() {
        const { context, displayName, groupByField, value } = this.group;
        this.props.dialogClose.push(
            this.dialog.add(FormViewDialog, {
                context,
                resId: value,
                resModel: groupByField.relation,
                title: _t("Edit: %s", displayName),
                onRecordSaved: () => this.props.list.load(),
            })
        );
    }

    canDeleteGroup() {
        const { deleteGroup } = this.props.activeActions;
        const { groupByField, value } = this.group;
        return deleteGroup && isRelational(groupByField) && value;
    }

    canEditGroup() {
        const { editGroup } = this.props.activeActions;
        const { groupByField, value } = this.group;
        return editGroup && isRelational(groupByField) && value;
    }
}

const groupConfigItems = registry.category("group_config_items");
groupConfigItems.add(
    "edit_group",
    {
        label: _t("Edit"),
        isVisible: ({ permissions }) => permissions.canEditGroup,
        class: "o_group_edit",
        icon: "edit",
        iconClass: "oi-filled",
        method: "editGroup",
    },
    { sequence: 20 }
);
groupConfigItems.add(
    "delete_group",
    {
        label: _t("Delete"),
        isVisible: ({ permissions }) => permissions.canDeleteGroup,
        class: "o_group_delete text-danger",
        icon: "delete",
        iconClass: "oi-filled",
        method: "deleteGroup",
    },
    { sequence: 30 }
);
