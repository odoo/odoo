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
import { useOwnedDialogs, useService } from "@web/core/utils/hooks";
import { SelectCreateDialog } from "@web/views/view_dialogs/select_create_dialog";

const isRTL = () => localization.direction === "rtl";
const isRowAction = (item) => Boolean(item?.el.closest(".o_create_choice_actions"));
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
    // icon), so Enter would open the choice's record instead of using it.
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

/**
 * Replaces the "New" button of a view whose arch root has a `create_choices`
 * attribute. That attribute names a model method returning what to offer:
 *
 * {
 *     new_label: "New Project" | false,  // blank row, creating as the plain New does
 *     choices: [{
 *         key, name, description?,
 *         method?, args?,       // called on the model: returns an action or a record id to open
 *         action?,              // or an action to run, given the view's default values
 *         context?,             // or neither: a new record in the form view, from this context
 *                               // and the view's default values
 *         res_model?, res_id?, can_edit?, can_delete?,  // the record behind the choice
 *     }],
 *     view_more: false | { title, domain, context, method },  // more choices, in a dialog
 * }
 */
export class CreateChoicesDropdown extends Component {
    static template = "web.CreateChoicesDropdown";
    static components = { Dropdown, DropdownItem };

    props = useProps({
        resModel: t.string(),
        method: t.string(),
        context: t.object(),
        getAdditionalContext: t.function().optional(),
        onCreate: t.function(),
        onReload: t.function().optional(),
        newButtonClasses: t.string(),
        label: t.string().optional(_t("New")),
        hotkey: t.string().optional("c"),
        isDisabled: t.boolean().optional(false),
        availableOffline: t.boolean().optional(false),
    });

    setup() {
        this.action = useService("action");
        this.dialog = useService("dialog");
        this.orm = useService("orm");
        this.offlinePlugin = usePlugin(OfflinePlugin);
        this.addDialog = useOwnedDialogs();
        this.navigationOptions = navigationOptions;
        this.state = proxy({ newLabel: false, choices: [], viewMore: false });
        onWillStart(() => this.loadChoices());
    }

    async loadChoices() {
        const update = (result) => {
            this.state.newLabel = result.new_label;
            this.state.choices = result.choices;
            this.state.viewMore = result.view_more;
        };
        update(
            await this.orm
                .cache({
                    type: "disk",
                    update: "always",
                    callback: (result, hasChanged) => hasChanged && update(result),
                })
                .call(this.props.resModel, this.props.method, [], {
                    context: this.props.context,
                })
        );
    }

    rowClass(choice) {
        const hasActions = choice.can_edit || choice.can_delete;
        return `btn btn-link o_create_choice d-flex align-items-center ${hasActions ? "pe-0" : ""}`;
    }

    async #leaveCurrentRecord() {
        const callbacks = this.env.__beforeLeave__?.callbacks || [];
        const results = await Promise.all(callbacks.map((callback) => callback({})));
        return !results.includes(false);
    }

    async select(choice) {
        if (!(await this.#leaveCurrentRecord())) {
            return;
        }
        if (choice.method) {
            const context = {
                ...this.props.context,
                ...this.props.getAdditionalContext?.(),
                ...choice.context,
            };
            const result = await this.orm.call(
                this.props.resModel,
                choice.method,
                choice.args || [],
                { context }
            );
            if (typeof result === "number") {
                return this.action.switchView("form", { resId: result });
            }
            return this.doAction(result);
        }
        if (choice.action) {
            // A copy, as running an action writes the context it runs with into it.
            const action = typeof choice.action === "string" ? choice.action : { ...choice.action };
            return this.doAction(action, {
                ...this.props.getAdditionalContext?.(),
                ...choice.context,
            });
        }
        if (this.env.config.viewType === "form") {
            return this.props.onCreate(choice.context);
        }
        return this.action.switchView("form", {
            resId: false,
            createContext: { ...this.props.getAdditionalContext?.(), ...choice.context },
        });
    }

    doAction(action, additionalContext) {
        return this.action.doAction(action, {
            additionalContext,
            onClose: ({ noReload } = {}) => !noReload && this.props.onReload?.(),
        });
    }

    onViewMore() {
        const { title, domain, context, method } = this.state.viewMore;
        this.addDialog(SelectCreateDialog, {
            title,
            noCreate: true,
            multiSelect: false,
            resModel: this.props.resModel,
            context,
            domain,
            onSelected: ([resId]) => this.select({ method, args: [[resId]] }),
        });
    }

    onEdit(choice) {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: choice.res_model,
            res_id: choice.res_id,
            views: [[false, "form"]],
        });
    }

    onDelete(choice) {
        this.dialog.add(ConfirmationDialog, {
            body: deleteConfirmationMessage,
            confirm: async () => {
                await this.orm.unlink(choice.res_model, [choice.res_id]);
                this.action.doAction("soft_reload");
            },
            confirmLabel: _t("Delete"),
            cancel: () => {},
        });
    }
}
