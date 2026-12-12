import { onWillDestroy } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { X2ManyFieldDialog } from "@web/views/fields/relational_utils";
import { FormController } from "@web/views/form/form_controller";
import { KanbanController } from "@web/views/kanban/kanban_controller";
import { ListController } from "@web/views/list/list_controller";
import { View } from "@web/views/view";

/**
 * A view displayed in the web client
 * @typedef DisplayedView
 * @property {number|false} [actionId] the action of the view, if any
 * @property {string} resModel the model of the view
 * @property {string} type e.g. "form"
 */

/**
 * The outermost view of each dialog, by id of the dialog (its DOM doesn't
 * tell the action of its view)
 * @type {Map<string, () => DisplayedView>}
 */
export const dialogViews = new Map();

/**
 * The record of the form shown in each dialog, by id of the dialog, the one
 * of the web client by ""
 * @type {Map<string, () => import("@web/model/relational_model/record").Record>}
 */
const formRecords = new Map();

/**
 * The actions menu of the view of each dialog, by id of the dialog, the one
 * of the web client by ""
 * @typedef ActionMenu
 * @property {boolean} isShown whether it shows the items acting on the
 *   records (in a list or kanban view, once some are selected)
 * @property {Set<string>} staticItems the keys of its items of the web
 *   client available (e.g. "duplicate"), the others being server actions
 * @type {Map<string, () => ActionMenu>}
 */
const actionMenus = new Map();

/**
 * @param {Object} controller a form, list or kanban controller
 * @param {() => boolean} isShown
 * @returns {ActionMenu} the menu, not shown while the records aren't loaded
 */
function getActionMenuOf(controller, isShown) {
    if (!controller.model.root) {
        return { isShown: false, staticItems: new Set() };
    }
    const items = Object.entries(controller.getStaticActionMenuItems());
    return {
        isShown: isShown(),
        staticItems: new Set(
            items.filter(([, item]) => !item.isAvailable || item.isAvailable()).map(([key]) => key)
        ),
    };
}

/**
 * Tracks the value of the component in the map while it's alive
 * @param {Map<string, Function>} map
 * @param {string} key
 * @param {Function} getValue
 */
function track(map, key, getValue) {
    map.set(key, getValue);
    onWillDestroy(() => {
        if (map.get(key) === getValue) {
            map.delete(key);
        }
    });
}

/**
 * @param {string | undefined} dialogId
 * @param {() => DisplayedView} getView
 */
function trackDialogView(dialogId, getView) {
    if (dialogId && !dialogViews.has(dialogId)) {
        track(dialogViews, dialogId, getView);
    }
}

patch(View.prototype, {
    /** Tracks the outermost view of its dialog, not the views it embeds */
    setup() {
        super.setup();
        trackDialogView(this.env.dialogId, () => {
            const { resModel, type } = this.props();
            return { actionId: this.env.config?.actionId, resModel, type };
        });
    },
});

patch(FormController.prototype, {
    /** Tracks its record and its actions menu, the ones of its dialog or of the web client */
    setup() {
        super.setup();
        track(formRecords, this.env.dialogId || "", () => this.model.root);
        track(actionMenus, this.env.dialogId || "", () => getActionMenuOf(this, () => true));
    },
});

patch(ListController.prototype, {
    /** Tracks its actions menu, the one of its dialog or of the web client */
    setup() {
        super.setup();
        track(actionMenus, this.env.dialogId || "", () =>
            getActionMenuOf(this, () => Boolean(this.hasSelectedRecords))
        );
    },
});

patch(KanbanController.prototype, {
    /** Tracks its actions menu, the one of its dialog or of the web client */
    setup() {
        super.setup();
        track(actionMenus, this.env.dialogId || "", () =>
            getActionMenuOf(this, () => Boolean(this.hasSelectedRecords))
        );
    },
});

patch(X2ManyFieldDialog.prototype, {
    /**
     * Tracks the form of the line it opens, shown without view, of no action
     * (not the one of the record of the line), and its record
     */
    setup() {
        super.setup();
        const dialogId = `dialog_${this.env.dialogData.id}`;
        trackDialogView(dialogId, () => ({
            actionId: false,
            resModel: this.record.resModel,
            type: "form",
        }));
        track(formRecords, dialogId, () => this.record);
    },
});

/**
 * @param {ParentNode} root the document, or the dialog on top of the others
 * @returns {ActionMenu | undefined} the actions menu of the view shown in the
 *   root, if any
 */
export function getActionMenu(root) {
    return actionMenus.get(root === document ? "" : root.closest(".o_dialog")?.id)?.();
}

/**
 * @param {ParentNode} root the document, or the dialog on top of the others
 * @returns {import("@web/model/relational_model/record").Record | undefined}
 *   the record of the form shown in the root, if any
 */
export function getFormRecord(root) {
    return formRecords.get(root === document ? "" : root.closest(".o_dialog")?.id)?.();
}

/**
 * @param {import("@web/webclient/actions/action_plugin").ActionPlugin} action
 * @returns {DisplayedView | undefined} the view of the current controller, if
 *   it's a window action
 */
export function getControllerView(action) {
    const controller = action.currentController;
    if (controller?.view) {
        return {
            actionId: controller.action.id,
            resModel: controller.action.res_model,
            type: controller.view.type,
        };
    }
}

/**
 * @param {ParentNode} root the document, or the dialog on top of the others
 * @param {import("@web/webclient/actions/action_plugin").ActionPlugin} action
 * @returns {DisplayedView | undefined} the view displayed in the root
 */
export function getDisplayedView(root, action) {
    return root === document
        ? getControllerView(action)
        : dialogViews.get(root.closest(".o_dialog")?.id)?.();
}
