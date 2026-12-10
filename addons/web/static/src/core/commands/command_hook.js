import { onMounted, onWillUnmount, usePlugin } from "@odoo/owl";
import { GlobalBusPlugin } from "@web/core/global_bus_plugin";
import { useHotkey } from "@web/core/hotkeys/hotkey_hook";
import { UIPlugin } from "@web/core/ui/ui_plugin";
import { uniqueId } from "@web/core/utils/functions";
import { commandRegistry } from "./command_registry";

/**
 * @typedef {import("./command_registry").CommandOptions} CommandOptions
 */

/**
 * This hook will add/delete the given command to/from the command registry,
 * and bind/unbind its hotkey, when the caller component will mount/unmount.
 *
 * @param {TranslatedString} name
 * @param {()=>(void | import("@web/core/commands/command_palette").CommandPaletteConfig)} action
 * @param {CommandOptions} [options]
 */
export function useCommand(name, action, options = {}) {
    const ui = usePlugin(UIPlugin);
    const key = uniqueId("command_");
    const command = { name, action, ...options };
    onMounted(() => {
        commandRegistry.add(key, command);
        if (!command.activeElement) {
            // Due to the way elements are mounted in the DOM by Owl (bottom-to-top),
            // we need to wait the next micro task tick to set the active element
            // of the command.
            Promise.resolve().then(() => {
                command.activeElement = ui.activeElement();
            });
        }
    });
    onWillUnmount(() => commandRegistry.delete(key));

    if (options.hotkey) {
        const globalBus = usePlugin(GlobalBusPlugin).bus;
        const { hotkeyOptions, isAvailable } = options;
        useHotkey(
            options.hotkey,
            async () => {
                const config = await action();
                if (config) {
                    globalBus.trigger("COMMAND:OPEN-PALETTE", { config });
                }
            },
            {
                ...hotkeyOptions,
                global: options.global,
                isAvailable: (...args) =>
                    (!isAvailable || isAvailable(...args)) &&
                    (!hotkeyOptions?.isAvailable || hotkeyOptions.isAvailable(...args)),
            }
        );
    }
}
