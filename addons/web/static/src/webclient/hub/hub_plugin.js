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

function getHubKey(activeModel, activeId, hubViewId) {
    return JSON.stringify([activeModel, activeId, hubViewId]);
}

/**
 * Shows the buttons of a hub view as tabs above the actions they open (its
 * items), on ``config.hub``. The server adds the hub to an action opened by
 * one of them for a record (``action.hub``), when the context gives the hub
 * view (``hub_view_ref``), e.g. from the projects.
 */
export class HubPlugin extends Plugin {
    #action = usePlugin(ActionPlugin);
    #orm = usePlugin(ORM);
    /** @type {Hub|null} */
    #hub = null;
    #saveMutex = new Mutex();

    setup() {
        this.#action.controllerSetups.use((controller, stack) => {
            const { action } = controller;
            if (action.target === "new") {
                return;
            }
            // drop hub if on the same action as previous (eg. tasks list > task form)
            if(stack.at(-2)?.action.jsId === action.jsId) return;
            
            if (action.hub) {
                this.#setupHub(controller, action.hub);
            } else if (!stack.some((ct) => this.#isCurrentHub(ct.action.hub))) {
                // we left the hub 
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

    #isCurrentHub(hubInfo) {
        const { active_model, active_id, view_id } = hubInfo || {};
        return !!hubInfo && this.#hub?.key === getHubKey(active_model, active_id, view_id);
    }

    /**
     * @param {Object} controller
     * @param {{ view_id: number, active_model: string, active_id: number, item_key: string }} hubInfo
     *  the hub of its action (``action.hub``)
     */
    #setupHub(controller, hubInfo) {
        const hub = this.#getHub(hubInfo.active_model, hubInfo.active_id, hubInfo.view_id);
        hub.activeItemKey = hubInfo.item_key;
        controller.config.hub = hub;
        controller.config.HubTabs = HubTabs;
    }

    /**
     * @returns {Hub} the current hub if it is the same, otherwise a new one
     */
    #getHub(activeModel, activeId, hubViewId, hubData = null) {
        const key = getHubKey(activeModel, activeId, hubViewId);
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
                activeItemKey: null,
                activeItem: () => hub.items().find((item) => item.key === hub.activeItemKey),
                toggleTabs: () => this.#toggleTabs(hub),
                saveSetting: (vals) => this.#saveSetting(hub, vals),
                openItem: (item, options = {}) =>
                    this.openItem(item, hub, { stackPosition: "replaceCurrentAction", ...options }),
            };
            hub.loaded = hubData ? Promise.resolve(this.#setHubData(hub, hubData)) : this.#loadHub(hub);
            this.#hub = hub;
        }
        return this.#hub;
    }

    async #loadHub(hub) {
        const { activeModel, activeId, hubViewId } = hub;
        const hubData = await this.#orm.call(activeModel, "web_get_hub", [[activeId]], {
            view_id: hubViewId,
        });
        this.#setHubData(hub, hubData);
    }

    #setHubData(hub, hubData) {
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
     * @param {string} activeModel
     * @param {number} activeId
     * @param {number|string} hubViewRef the id or xmlid of the hub view
     * @returns {Promise<{ hub: Hub, item: HubItem }|null>} the hub, and its
     *  first pinned item or its first item
     */
    async getDefaultItem(activeModel, activeId, hubViewRef) {
        const hubData = await this.#orm.call(activeModel, "web_get_hub", [[activeId]], {
            context: { hub_view_ref: hubViewRef },
        });
        if (!hubData) {
            return null;
        }
        const hub = this.#getHub(activeModel, activeId, hubData.view_id, hubData);
        const items = hub.items();
        const pinnedItems = hub
            .pinnedItemKeys()
            .map((key) => items.find((item) => item.key === key))
            .filter(Boolean);
        const item = pinnedItems[0] || items[0];
        return item ? { hub, item } : null;
    }

    /**
     * @param {HubItem} item
     * @param {Hub} hub
     * @param {Object} [options] options of the action
     */
    async openItem(item, { activeModel, activeId, hubViewId }, options = {}) {
        const { newWindow, ...actionOptions } = options;
        return this.#action.doActionButton(
            {
                type: item.type,
                name: item.name,
                resModel: activeModel,
                resId: activeId,
                // for the server to add the hub to the action (not passed on
                // to the context of the action, as any *_view_ref)
                context: { hub_view_ref: hubViewId },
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
    // the hub view is given by the context of the action displaying the record
    // (not passed on to the context of the actions it opens)
    const hubViewRef = actionPlugin.currentController?.action.context?.hub_view_ref;
    if(!activeModel || !activeId){
        throw new Error('hub_default: requires an active model');
    }
    if (!hubViewRef) {
        throw new Error("hub_default: requires a hub_view_ref in the context");
    }
    const defaultItem = await hubPlugin.getDefaultItem(activeModel, activeId, hubViewRef);
    if (!defaultItem) {
        throw new Error(`hub_default: no item to open for ${activeModel} record ${activeId}`);
    }
    return hubPlugin.openItem(defaultItem.item, defaultItem.hub, options);
}

registry.category("actions").add("hub_default", hubDefaultAction);
