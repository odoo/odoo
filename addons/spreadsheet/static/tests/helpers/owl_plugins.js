// @ts-check

import { hooks, owlPlugins, registries } from "@odoo/o-spreadsheet";
import {
    App,
    Component,
    providePlugins,
    signal,
    types,
    usePlugin,
    useProps,
    useScope,
    xml,
} from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";

const { useSpreadsheetProviders } = hooks;
const { NotificationPlugin } = owlPlugins;
const { spreadsheetProvidersRegistry } = registries;

/**
 * @typedef {import("@odoo/owl").PluginConstructor} PluginConstructor
 * @typedef {import("@odoo/owl").PluginInstance} PluginInstance
 *
 * @template T
 * @typedef {<T extends PluginConstructor>(plugin: T) => PluginInstance<T>} OwlPluginGetter
 */

class PluginParent extends Component {
    static template = xml/*xml*/ `<div/>`;
    props = useProps({
        providedPlugins: types.array(),
        registerCallback: types.function(),
        owlPluginsConfig: types.object(),
    });

    setup() {
        useSpreadsheetProviders({
            model: this.props.owlPluginsConfig.model,
            spreadsheetRef: signal.ref(),
            getPopoverContainerRect: () => ({ x: 0, y: 0, width: 1000, height: 1000 }),
        });
        providePlugins(this.props.providedPlugins, this.props.owlPluginsConfig);

        const scope = useScope();
        const getPlugin = createGetPluginFunctionFromScope(scope);
        this.props.registerCallback({ getPlugin, scope });
    }
}

export function makeOwlPluginManager(providedPlugins, owlPluginsConfig) {
    const app = new App({ test: true, translateFn: _t });

    let getPlugin = undefined;
    let scope = undefined;

    app.createRoot(PluginParent, {
        props: {
            providedPlugins,
            registerCallback: (params) => {
                getPlugin = params.getPlugin;
                scope = params.scope;
            },
            owlPluginsConfig,
        },
    });

    if (!getPlugin || !scope) {
        throw new Error("Failed to create owl plugin container");
    }

    return { getPlugin, scope, model: owlPluginsConfig.model };
}

function createGetPluginFunctionFromScope(scope) {
    return (plugin) => {
        let instance = undefined;
        scope.run(() => (instance = usePlugin(plugin)));
        if (!instance) {
            throw new Error(`Plugin ${plugin.name} not found`);
        }
        return instance;
    };
}

/** Use a fake (empty) notification plugin to avoid using window.alert in tests */
export function useFakeNotificationPlugin(callbacks) {
    class FakeNotificationPlugin extends NotificationPlugin {
        notifyUser = callbacks.notifyUser || (() => {});
        raiseError = callbacks.raiseError || (() => {});
        askConfirmation = callbacks.askConfirmation || (() => {});
    }

    spreadsheetProvidersRegistry.replace(NotificationPlugin.id, FakeNotificationPlugin);
}
