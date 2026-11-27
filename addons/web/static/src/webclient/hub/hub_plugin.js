import { Plugin, signal, useListener, usePlugin } from "@odoo/owl";
import { rpcBus } from "@web/core/network/rpc";
import { ORM, UPDATE_METHODS } from "@web/core/orm_plugin";
import { registry } from "@web/core/registry";
import { services } from "@web/core/services";
import { user } from "@web/core/user";
import { Mutex } from "@web/core/utils/concurrency";
import { ActionPlugin } from "@web/webclient/actions/action_plugin";
import { HubTabs } from "./hub_tabs";

/**
 * @typedef {Object} HubItem a button of the hub view (see ``web_get_hub``)
 * @property {string} key e.g. "object:action_view_tasks"
 * @property {"object"|"action"} type
 * @property {string} name
 * @property {string} string
 * @property {Object} context
 */

/**
 * @typedef {Object} Hub the hub of a record (``config.hub``), shared by the
 *  controllers of its items. Only one of them is in the stack at a time.
 * @property {string} key
 * @property {string} activeModel
 * @property {number} activeId
 * @property {number} hubViewId
 * @property {string} parentJsId the controller whose action chose the hub view
 * @property {string|null} activeItemKey
 * @property {() => HubItem|undefined} activeItem undefined if the current controller isn't an item
 * @property {import("@odoo/owl").Signal<HubItem[]>} items
 * @property {import("@odoo/owl").Signal<string[]>} pinnedItemKeys
 * @property {import("@odoo/owl").Signal<boolean>} showTabs
 * @property {import("@odoo/owl").Signal<string>} displayName
 * @property {Promise} loaded
 * @property {() => Promise} toggleTabs
 * @property {(vals: Object) => Promise} saveSetting
 * @property {(item: HubItem, options?: Object) => Promise} openItem
 */

function hubSettingKey(activeModel, activeId) {
    return `${activeModel},${activeId}`;
}

/**
 * @returns {{ pinned_item_keys: string[], show_tabs: boolean }}
 */
function getHubSetting(activeModel, activeId) {
    return {
        pinned_item_keys: [],
        show_tabs: false,
        ...user.settings.hub_config_ids?.[hubSettingKey(activeModel, activeId)],
    };
}

function getHubViewId(action) {
    const hubView = action?.hub_view_id;
    return (Array.isArray(hubView) ? hubView[0] : hubView) || false;
}

/**
 * @returns {{ resModel: string|undefined, hubViewId: number|false }}
 */
function getControllerInfo(controller) {
    const { action, props, extraState } = controller;
    return {
        resModel: props.resModel || action.res_model || extraState?.hub?.res_model,
        hubViewId: getHubViewId(action) || extraState?.hub?.view_id || false,
    };
}

/**
 * Shows the buttons of a hub view as tabs above the actions they open (its
 * items), on ``config.hub``. A controller shows the hub when:
 *  - its parent (the previous controller) belongs to an action with a
 *    ``hub_view_id``, e.g. the projects;
 *  - it is opened for a record (``active_id``) of the model of its parent;
 *  - it is one of the items of the hub, e.g. the tasks of a project.
 */
export class HubPlugin extends Plugin {
    #action = usePlugin(ActionPlugin);
    #orm = usePlugin(ORM);
    /** @type {Hub|null} */
    #hub = null;
    #saveMutex = new Mutex();

    setup() {
        this.#action.controllerSetups.use((controller, stack) => {
            if (controller.action.target === "new") {
                return;
            }
            // the action isn't loaded again when restored as a breadcrumb
            const hubViewId = getHubViewId(controller.action);
            if (hubViewId) {
                controller.extraState.hub = {
                    ...controller.extraState.hub,
                    res_model: controller.action.res_model,
                    view_id: hubViewId,
                };
            }
            const activeRecord = this.#getActiveRecord(controller, stack);
            if (activeRecord) {
                this.#setupHub(controller, activeRecord);
            } else if (!stack.some(({ jsId }) => jsId === this.#hub?.parentJsId)) {
                // the hub is left; kept otherwise, e.g. on a task opened from
                // the tasks of a project
                this.#hub = null;
            }
        });
        // the items depend on the values of the record
        useListener(rpcBus, "RPC:RESPONSE", (ev) => {
            const { model, method } = ev.detail.data.params || {};
            const hub = this.#hub;
            if (hub && model === hub.activeModel && UPDATE_METHODS.includes(method)) {
                if (!ev.detail.error) {
                    hub.loaded = this.#loadHub(hub);
                }
            }
        });
    }

    /**
     * @returns {{ activeModel: string, activeId: number, hubViewId: number, parent: Object }|null}
     */
    #getActiveRecord(controller, stack) {
        const { active_model, active_id: activeId } = controller.action.context || {};
        const parent = stack.at(-2);
        if (!activeId || !parent) {
            return null;
        }
        const { resModel: parentModel, hubViewId } = getControllerInfo(parent);
        let activeModel = active_model || controller.extraState.hub?.active_model;
        if (!activeModel && parent.props.resId === activeId) {
            activeModel = parentModel;
        }
        if (!hubViewId || !activeModel || activeModel !== parentModel) {
            return null;
        }
        return { activeModel, activeId, hubViewId, parent };
    }

    #setupHub(controller, activeRecord) {
        const { activeModel, activeId, hubViewId, parent } = activeRecord;
        const hub = this.#getHub(activeModel, activeId, hubViewId);
        hub.parentJsId = parent.jsId;
        const { button } = controller;
        const activeItemKey =
            controller.extraState.hub?.item_key ||
            (button && `${button.type}:${button.name}`) ||
            (controller.action.id && `action:${controller.action.id}`) ||
            null;
        controller.extraState.hub = {
            ...controller.extraState.hub,
            active_model: activeModel,
            item_key: activeItemKey,
        };
        hub.activeItemKey = activeItemKey;
        controller.config.hub = hub;
        controller.config.HubTabs = HubTabs;
        // e.g. "Project X - Tasks"
        hub.loaded.then(() => {
            const activeItem = hub.activeItem();
            if (activeItem) {
                controller.config.setDisplayName(`${hub.displayName()} - ${activeItem.string}`);
            }
        });
    }

    /**
     * @returns {Hub} the current hub if it is the same, otherwise a new one
     */
    #getHub(activeModel, activeId, hubViewId) {
        const key = JSON.stringify([activeModel, activeId, hubViewId]);
        if (this.#hub?.key !== key) {
            const setting = getHubSetting(activeModel, activeId);
            const hub = {
                key,
                activeModel,
                activeId,
                hubViewId,
                items: signal([]),
                pinnedItemKeys: signal(setting.pinned_item_keys),
                showTabs: signal(setting.show_tabs),
                displayName: signal(""),
                parentJsId: null,
                activeItemKey: null,
                activeItem: () => hub.items().find((item) => item.key === hub.activeItemKey),
                toggleTabs: () => this.#toggleTabs(hub),
                saveSetting: (vals) => this.#saveSetting(hub, vals),
                openItem: (item, options = {}) =>
                    this.openItem(item, hub, { stackPosition: "replaceCurrentAction", ...options }),
            };
            hub.loaded = this.#loadHub(hub);
            this.#hub = hub;
        }
        return this.#hub;
    }

    async #loadHub(hub) {
        const { activeModel, activeId, hubViewId } = hub;
        const hubData = await this.#orm.call(activeModel, "web_get_hub", [[activeId]], {
            view_id: hubViewId,
        });
        hub.items.set(hubData.items);
        hub.displayName.set(hubData.display_name);
    }

    /**
     * @param {Hub} hub
     * @param {{ pinned_item_keys?: string[], show_tabs?: boolean }} vals
     */
    async #saveSetting(hub, vals) {
        if ("pinned_item_keys" in vals) {
            hub.pinnedItemKeys.set(vals.pinned_item_keys);
        }
        if ("show_tabs" in vals) {
            hub.showTabs.set(vals.show_tabs);
        }
        user.updateUserSettings("hub_config_ids", {
            ...user.settings.hub_config_ids,
            [hubSettingKey(hub.activeModel, hub.activeId)]: {
                ...getHubSetting(hub.activeModel, hub.activeId),
                ...vals,
            },
        });
        await this.#saveMutex.exec(() =>
            this.#orm.call("res.users.settings", "set_hub_setting", [
                user.settings.id,
                hub.activeModel,
                hub.activeId,
                vals,
            ])
        );
    }

    async #toggleTabs(hub) {
        if (hub.showTabs()) {
            return this.#saveSetting(hub, { show_tabs: false });
        }
        const vals = { show_tabs: true };
        // first time: start from the default setting of the server
        const settingKey = hubSettingKey(hub.activeModel, hub.activeId);
        const hasSetting = settingKey in (user.settings.hub_config_ids || {});
        if (!hasSetting) {
            const { pinned_item_keys } = await this.#orm.call(
                "res.users.settings",
                "get_default_hub_setting",
                [user.settings.id, hub.activeModel, hub.activeId]
            );
            if (pinned_item_keys) {
                vals.pinned_item_keys = pinned_item_keys;
            }
        }
        // nothing pinned: pin the first item
        const pinnedItemKeys = vals.pinned_item_keys || hub.pinnedItemKeys();
        const [firstItem] = hub.items();
        if (!pinnedItemKeys.length && firstItem) {
            vals.pinned_item_keys = [firstItem.key];
        }
        return this.#saveSetting(hub, vals);
    }

    /**
     * @returns {Promise<HubItem|null>} the first pinned item, or the first item
     */
    async getDefaultItem(activeModel, activeId, hubViewId) {
        const hub = this.#getHub(activeModel, activeId, hubViewId);
        await hub.loaded;
        const items = hub.items();
        const pinnedItems = hub
            .pinnedItemKeys()
            .map((key) => items.find((item) => item.key === key))
            .filter(Boolean);
        return pinnedItems[0] || items[0] || null;
    }

    async openItem(item, { activeModel, activeId }, options = {}) {
        const { newWindow, ...actionOptions } = options;
        return this.#action.doActionButton(
            {
                type: item.type,
                name: item.name,
                resModel: activeModel,
                resId: activeId,
                buttonContext: item.context,
                ...actionOptions,
            },
            { newWindow }
        );
    }
}

services.add(HubPlugin);

/**
 * Opens the default item of the hub of the active record, e.g.
 * <kanban action="hub_default" type="action">.
 */
async function hubDefaultAction(actionDescr, options) {
    const hubPlugin = usePlugin(HubPlugin);
    const actionPlugin = usePlugin(ActionPlugin);

    const { active_model: activeModel, active_id: activeId } = actionDescr.context || {};
    const parentController = actionPlugin.currentController;
    if(!parentController){
        throw new Error(`hub_default: missing parent controller`);
    }
    const { resModel: parentModel, hubViewId } = getControllerInfo(parentController);
    if(parentModel !== activeModel){
        throw new Error(`hub_default: the active_model (${activeModel}) must be of the model displayed (${parentModel})`);
    }
    if(!hubViewId){
        throw new Error(`hub_default: hub_default action requires a hub_view_id`);
    }
    const item = await hubPlugin.getDefaultItem(activeModel, activeId, hubViewId);
    if(!item){
        throw new Error('hub_default: no item to open');
    }
    return hubPlugin.openItem(item, { activeModel, activeId }, options);
}

registry.category("actions").add("hub_default", hubDefaultAction);
