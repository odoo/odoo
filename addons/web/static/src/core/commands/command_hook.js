import { onMounted, onWillUnmount } from "@odoo/owl";
import { commandRegistry } from "./command_registry";

/**
 * @typedef {import("./command_registry").CommandOptions} CommandOptions
 */

/**
 * This hook will add/delete the given command to/from the command registry
 * when the caller component will mount/unmount.
 *
 * @param {TranslatedString} name
 * @param {()=>(void | import("@web/core/commands/command_palette").CommandPaletteConfig)} action
 * @param {CommandOptions} [options]
 */
export function useCommand(name, action, options = {}) {
    const command = { name, action, ...options };
    onMounted(() => commandRegistry.add(command));
    onWillUnmount(() => commandRegistry.delete(command));
}
