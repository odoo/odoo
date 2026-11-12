import { onMounted, onWillUnmount, useScope } from "@odoo/owl";

/**
 * @typedef {import("./command_plugin").CommandOptions} CommandOptions
 */

/**
 * This hook will subscribe/unsubscribe the given subscription
 * when the caller component will mount/unmount.
 *
 * @param {TranslatedString} name
 * @param {()=>(void | import("@web/core/commands/command_palette").CommandPaletteConfig)} action
 * @param {CommandOptions} [options]
 */
export function useCommand(name, action, options = {}) {
    // By id: frontend bundles don't load CommandPlugin, so importing it would break them.
    const commandService = useScope().pluginManager.getPluginById("CommandPlugin");
    let remove;
    onMounted(() => {
        remove = commandService.add(name, action, options);
    });
    onWillUnmount(() => remove?.());
}
