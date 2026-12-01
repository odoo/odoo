import { Component, onWillStart, proxy, t, usePlugin, useProps } from "@odoo/owl";
import {
    ConfirmationDialog,
    deleteConfirmationMessage,
} from "@web/core/confirmation_dialog/confirmation_dialog";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { localization } from "@web/core/l10n/localization";
import { _t } from "@web/core/l10n/translation";
import { OfflinePlugin } from "@web/core/offline/offline_plugin";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";

const isRTL = () => localization.direction === "rtl";
const isRowAction = (item) => Boolean(item?.el.closest(".o_template_icon_group"));
const rowsOf = (navigator) => navigator.items.filter((item) => !isRowAction(item));

/** Activates the next row in the `step` direction, skipping the rows' actions. */
function moveToRow(navigator, step) {
    const move = step > 0 ? () => navigator.next() : () => navigator.previous();
    for (let i = 0; i < navigator.items.length; i++) {
        move();
        if (!isRowAction(navigator.activeItem)) {
            return;
        }
    }
}

/** Steps into the actions of the active row, and back out of them. */
function moveWithinRow(navigator, step) {
    const { items, activeItemIndex } = navigator;
    const target = items[activeItemIndex + step];
    if (activeItemIndex < 0 || !target) {
        return;
    }
    // Stepping in has to land on an action, stepping out has to start from one,
    // which is what keeps a row from reaching its neighbour's actions.
    if (isRowAction(step > 0 ? target : items[activeItemIndex])) {
        target.setActive();
    }
}

// The hotkeys are given as objects so that deepMerge keeps the flags the
// framework sets on them.
const navigationOptions = {
    // false: the default would target each row's first nested <button> (the edit
    // icon), so Enter would open the template instead of using it.
    shouldFocusChildInput: false,
    hotkeys: {
        // Up and down walk the rows, left and right reach the actions of a row.
        // Tab is left alone, so it still steps through every item.
        arrowdown: { callback: (navigator) => moveToRow(navigator, 1) },
        arrowup: { callback: (navigator) => moveToRow(navigator, -1) },
        arrowright: { callback: (navigator) => moveWithinRow(navigator, isRTL() ? -1 : 1) },
        arrowleft: { callback: (navigator) => moveWithinRow(navigator, isRTL() ? 1 : -1) },
        // Rows again, otherwise End would land on a row's last action.
        home: (navigator) => rowsOf(navigator)[0]?.setActive(),
        end: (navigator) => rowsOf(navigator).at(-1)?.setActive(),
        // Rebound because the rows are <span>, not <button>.
        space: (navigator) => navigator.activeItem?.select(),
    },
};

// Classes of the "New" button rendered by each view's controller
const NEW_BUTTON_CLASSES = {
    form: "btn btn-outline-primary o_form_button_create",
    kanban: "btn btn-primary o-kanban-button-new",
    list: "btn btn-primary o_list_button_add",
};

/**
 * Replaces a view's "New" button: once templates exist, it becomes a dropdown
 * to create a blank record or one from a template.
 */
export class NewFromTemplateDropdown extends Component {
    static template = "web.NewFromTemplateDropdown";
    static components = {
        Dropdown,
        DropdownItem,
    };

    props = useProps({
        newButtonClasses: t.string().optional(),
        string: t.string().optional(_t("New")),
        hotkey: t.string().optional("c"),
        isDisabled: t.boolean().optional(false),
        // Only the plain button can be used offline
        availableOffline: t.boolean().optional(false),
        newItemLabel: t.string(),
        onCreate: t.function(),
        resModel: t.string(),
        domain: t.array().optional([]),
        // (cachedOrm) => templates. Must return the cached RPC's result as is,
        // so that the cache can refresh the list.
        loadTemplates: t.function().optional(),
        onSelectTemplate: t.function(),
        limit: t.number().optional(),
        onViewMore: t.function().optional(),
    });

    setup() {
        this.action = useService("action");
        this.dialog = useService("dialog");
        this.orm = useService("orm");
        this.offlinePlugin = usePlugin(OfflinePlugin);
        this.navigationOptions = navigationOptions;
        this.state = proxy({
            canEditTemplates: false,
            canDeleteTemplates: false,
            templates: [],
        });
        onWillStart(this.onWillStart);
    }

    async onWillStart() {
        const cachedOrm = this.orm.cache({
            type: "disk",
            update: "always",
            callback: (result, hasChanged) => {
                if (hasChanged) {
                    this.state.templates = result;
                    this.loadAccessRights();
                }
            },
        });
        const { domain, loadTemplates, resModel } = this.props;
        this.state.templates = await (loadTemplates
            ? loadTemplates(cachedOrm)
            : cachedOrm.searchRead(resModel, domain, ["id", "name"]));
        await this.loadAccessRights();
    }

    async loadAccessRights() {
        if (!this.state.templates.length) {
            return;
        }
        const { resModel } = this.props;
        // Checked on the templates themselves, as record rules may restrict them
        const ids = this.state.templates.map((template) => template.id);
        [this.state.canEditTemplates, this.state.canDeleteTemplates] = await Promise.all([
            user.checkAccessRight(resModel, "write", ids),
            user.checkAccessRight(resModel, "unlink", ids),
        ]);
    }

    get buttonClasses() {
        return (
            this.props.newButtonClasses ||
            NEW_BUTTON_CLASSES[this.env.config?.viewType] ||
            "btn btn-primary"
        );
    }

    get canManageTemplates() {
        return this.state.canEditTemplates || this.state.canDeleteTemplates;
    }

    get showDropdown() {
        return this.state.templates.length > 0 && !this.offlinePlugin.isOffline();
    }

    get displayedTemplates() {
        const { limit } = this.props;
        return limit ? this.state.templates.slice(0, limit) : this.state.templates;
    }

    get displayViewMore() {
        const { limit, onViewMore } = this.props;
        return Boolean(limit && onViewMore && this.state.templates.length > limit);
    }

    get templateItemClasses() {
        let classes = "btn btn-link o_new_from_template_dropdown_item d-flex align-items-center";
        if (this.canManageTemplates) {
            classes += " pe-0";
        }
        return classes;
    }

    onEditTemplate(templateId) {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: this.props.resModel,
            res_id: templateId,
            views: [[false, "form"]],
        });
    }

    onDeleteTemplate(templateId) {
        this.dialog.add(ConfirmationDialog, {
            body: deleteConfirmationMessage,
            confirm: async () => {
                await this.orm.unlink(this.props.resModel, [templateId]);
                this.action.doAction("soft_reload");
            },
            cancel: () => {},
        });
    }
}
